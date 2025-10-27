#!/usr/bin/env python
# encoding: utf-8

from api.db.services.assessment_service import AssessmentService
from typing import Dict, List, Tuple

# 可选：使用 LLM 生成个性化建议（与主对话相同底层模型）
try:
    from camel.societies import RolePlaying  # type: ignore
    from api.settings import CHAT_MDL  # type: ignore
except Exception:  # 环境缺少 camel 时，保持纯规则模式
    RolePlaying = None  # type: ignore
    CHAT_MDL = None  # type: ignore


def _reverse_score(raw_score: int) -> int:
    """将 1-4 分反向为 4-1。"""
    return 5 - raw_score


def calculate_sas_score(answers: List[int], reverse_indices: List[int] = None) -> Tuple[int, List[int]]:
    """计算SAS量表标准分，并返回处理后的逐题分数。

    - answers: 原始 1..4 计分
    - reverse_indices: 需要反向计分的题目序号（1-based）
    """
    reverse_indices = reverse_indices or []
    processed = []
    for idx, sc in enumerate(answers, start=1):
        if idx in reverse_indices:
            processed.append(_reverse_score(int(sc)))
        else:
            processed.append(int(sc))

    rough_score = sum(processed)
    standard_score = int(rough_score * 1.25)  # 粗分乘以1.25得到标准分
    return standard_score, processed


def get_sas_result(score: int) -> str:
    """解释SAS得分"""
    if score < 50:
        return "焦虑水平在正常范围内"
    elif score < 60:
        return "轻度焦虑"
    elif score < 70:
        return "中度焦虑"
    else:
        return "重度焦虑"


def _dimension_analysis(processed_scores: List[int]) -> Dict[str, Dict[str, float]]:
    """按维度聚合 5 项题目，输出每个维度的平均分和等级。

    这里基于当前题目设计进行简化分组：
    1. 紧张-焦虑：第1题
    2. 恐惧-惊恐：第2、3题
    3. 躯体化/解离：第4题
    4. 消极预期（反向题已处理）：第5题
    """
    dim_map = {
        "紧张-焦虑": [1],
        "恐惧-惊恐": [2, 3],
        "躯体化/解离": [4],
        "消极预期": [5],
    }

    def level_name(avg: float) -> str:
        # 1-4 平均分阈值映射
        if avg < 1.5:
            return "低"
        if avg < 2.5:
            return "偏高"
        if avg < 3.5:
            return "中高"
        return "显著偏高"

    dim_stats: Dict[str, Dict[str, float]] = {}
    for dim, idx_list in dim_map.items():
        vals = [processed_scores[i - 1] for i in idx_list if 0 < i <= len(processed_scores)]
        if not vals:
            continue
        avg = sum(vals) / len(vals)
        dim_stats[dim] = {
            "avg": round(avg, 2),
            "level": level_name(avg),
        }
    return dim_stats


def _trend_text(user_id: int, current_score: int) -> str:
    history = AssessmentService.get_assessment_history(user_id) if user_id is not None else []
    if not history:
        return "首次评估，无历史对比记录。"
    # 历史第一条为最近一条
    last_time, _scores, last_total, _result = history[0]
    delta = current_score - int(last_total)
    if delta == 0:
        return f"与上次（{last_time}）持平。"
    direction = "上升" if delta > 0 else "下降"
    return f"较上次（{last_time}）{direction}{abs(delta)}分。"


def _rule_based_suggestions(dim_stats: Dict[str, Dict[str, float]]) -> List[str]:
    suggestions = []
    for dim, stat in dim_stats.items():
        level = stat["level"]
        if dim == "紧张-焦虑":
            if level in ("中高", "显著偏高"):
                suggestions.append("尝试呼吸放松与渐进性肌肉放松，每天2次，每次5-10分钟。")
        if dim == "恐惧-惊恐":
            if level in ("偏高", "中高", "显著偏高"):
                suggestions.append("记录触发恐惧的场景，进行从易到难的暴露练习；必要时寻求专业支持。")
        if dim == "躯体化/解离":
            if level in ("中高", "显著偏高"):
                suggestions.append("关注睡眠与运动，建立规律作息；必要时进行躯体化症状的医学排查。")
        if dim == "消极预期":
            if level in ("偏高", "中高", "显著偏高"):
                suggestions.append("运用认知重评：写下最担心的事件、证据与替代想法，形成更平衡的判断。")
    if not suggestions:
        suggestions.append("目前总体风险较低，保持良好作息与社会支持。")
    return suggestions


def _llm_personal_feedback(user_id: int, total_score: int, level_text: str,
                           processed_scores: List[int], dim_stats: Dict[str, Dict[str, float]]) -> str:
    if CHAT_MDL is None or RolePlaying is None:
        return ""
    try:
        task_prompt = "作为心理评估解释专家，请基于SAS结果给出简洁、可执行的建议。"
        rp = RolePlaying(
            assistant_role_name="心理评估解释专家",
            assistant_agent_kwargs=dict(model=CHAT_MDL),
            user_role_name="在校大学生",
            user_agent_kwargs=dict(model=CHAT_MDL),
            task_prompt=task_prompt,
            with_task_specify=False,
            output_language='中文'
        )
        input_msg = rp.init_chat()
        input_msg.content = (
            "请根据以下数据，提供3-5条个性化建议，每条≤30字，避免医学诊断用语。\n"
            f"总分: {total_score}（{level_text}）；\n"
            f"逐题(1..n，经反向处理): {processed_scores};\n"
            f"维度: {dim_stats}。\n"
            "建议以要点列表输出。"
        )
        resp, _ = rp.step(input_msg)
        return resp.msg.content.strip()
    except Exception:
        return ""


def process_sas_scores(user_id, *scores):
    """处理SAS评估分数（增强版：反向计分 + 维度分析 + 趋势 + 可选LLM建议）。"""
    # 仅第5题为反向题（依据当前题目设计）
    reverse_indices = [5]
    total_score, processed = calculate_sas_score(list(scores), reverse_indices=reverse_indices)
    level_text = get_sas_result(total_score)

    # 维度分析
    dim_stats = _dimension_analysis(processed)
    dim_lines = [f"- {dim}：平均{stat['avg']}（{stat['level']}）" for dim, stat in dim_stats.items()]

    # 趋势
    trend = _trend_text(user_id, total_score) if user_id is not None else ""

    # 规则建议
    suggestions = _rule_based_suggestions(dim_stats)
    sug_lines = [f"- {sug}" for sug in suggestions]

    # 可选 LLM 建议
    llm_text = _llm_personal_feedback(user_id, total_score, level_text, processed, dim_stats)

    # 保存评估结果到数据库（result 字段仍保存等级文本，保持兼容）
    if user_id is not None:
        AssessmentService.save_assessment(user_id, list(scores), total_score, level_text)

    # 预处理需要插入到 f-string 的包含反斜杠的内容，避免在 f-string 表达式里直接出现反斜杠
    dim_lines_html = '</br>'.join(dim_lines)
    sug_lines_html = '</br>'.join(sug_lines)
    llm_block = ''
    if llm_text:
        llm_block = '个性化建议（模型生成）：</br>' + llm_text.replace('\n', '</br>')

    detailed_result = f"""
评估完成！</br>

您的SAS标准分为：<b>{total_score}</b>（{level_text}）</br>
{trend}</br>

分维度分析：</br>
{dim_lines_html}</br>

基于规则的建议：</br>
{sug_lines_html}</br>

{llm_block}

参考说明：</br>
- 50分以下：焦虑水平在正常范围内</br>
- 50-59分：轻度焦虑</br>
- 60-69分：中度焦虑</br>
- 70分以上：重度焦虑</br>
</br>
注意：本测评仅供参考，如有需要请咨询专业心理医生。
    """
    return detailed_result
