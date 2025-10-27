#!/usr/bin/env python
# encoding: utf-8
from api.db.services.assessment_service import AssessmentService
from api.db.services.conversation_service import ConversationService
from api.db.services.emotion_service import EmotionService
import matplotlib.pyplot as plt
from camel.agents import ChatAgent
from camel.messages import BaseMessage
from api.settings import CHAT_MDL
from typing import Dict, Any, Tuple


def get_stats_text(user_id):
    """获取统计文本"""
    assessment_stats = AssessmentService.get_assessment_stats(user_id=user_id)
    conversation_stats = ConversationService.get_conversation_stats(user_id=user_id)

    return f"""
### Overall Statistics
- Total Assessments: {assessment_stats['total_assessments']}
- Average Score: {assessment_stats['average_score']}
- Score Range: {assessment_stats['score_range']['min']} - {assessment_stats['score_range']['max']}

### Last 7 Days Activity
- Total Conversations: {conversation_stats['total_conversations']}
- Active Days: {conversation_stats['active_days']}
    """


def generate_stats_charts(user_id):
    """生成统计图表"""
    # 获取统计数据
    emotion_stats = EmotionService.get_emotion_stats(days=7, user_id=user_id)
    assessment_stats = AssessmentService.get_assessment_stats(user_id=user_id)
    conversation_stats = ConversationService.get_conversation_stats(days=7, user_id=user_id)

    # 创建图表
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15, 5))

    # 中文情绪映射到英文
    emotion_en_map = {
        '焦虑': 'Anxiety',
        '抑郁': 'Depression',
        '愤怒': 'Anger',
        '积极': 'Positive',
        '平静': 'Calm'
    }

    result_en_map = {
        "焦虑水平在正常范围内": "Normal",
        "轻度焦虑": "Mild Anxiety",
        "中度焦虑": "Moderate Anxiety",
        "重度焦虑": "Severe Anxiety"
    }

    # 1. 情绪分布图
    if emotion_stats['total_distribution']:
        emotions = list(emotion_stats['total_distribution'].keys())
        counts = list(emotion_stats['total_distribution'].values())
        # 转换情绪标签为英文
        emotions_en = [emotion_en_map.get(e, e) for e in emotions]
        ax1.bar(emotions_en, counts)
        ax1.set_title('7-Day Emotion Distribution')
        ax1.tick_params(axis='x', rotation=45)
    else:
        ax1.text(0.5, 0.5, 'No Emotion Data', ha='center', va='center')
        ax1.set_axis_off()

    # 2. 评估结果分布
    if assessment_stats['result_distribution']:
        results = list(assessment_stats['result_distribution'].keys())
        counts = list(assessment_stats['result_distribution'].values())
        # 转换结果标签为英文
        results_en = [result_en_map.get(r, r) for r in results]
        ax2.pie(counts, labels=results_en, autopct='%1.1f%%')
        ax2.set_title('Assessment Results Distribution')
    else:
        ax2.text(0.5, 0.5, 'No Assessment Data', ha='center', va='center')
        ax2.set_axis_off()

    # 3. 对话活跃度
    if conversation_stats['daily_counts']:
        dates = list(conversation_stats['daily_counts'].keys())
        counts = list(conversation_stats['daily_counts'].values())
        ax3.plot(dates, counts, marker='o')
        ax3.set_title('Daily Conversation Count')
        ax3.set_xlabel('Date')
        ax3.set_ylabel('Count')
        ax3.tick_params(axis='x', rotation=45)
    else:
        ax3.text(0.5, 0.5, 'No Conversation Data', ha='center', va='center')
        ax3.set_axis_off()

    plt.tight_layout()
    return fig


# ===== Agent 化封装 =====
def _compute_stats_data(user_id: int, days: int = 7) -> Dict[str, Any]:
    """聚合统计原始数据，供工具与Agent使用。"""
    return {
        "emotion_stats": EmotionService.get_emotion_stats(days=days, user_id=user_id),
        "assessment_stats": AssessmentService.get_assessment_stats(user_id=user_id),
        "conversation_stats": ConversationService.get_conversation_stats(days=days, user_id=user_id),
        "days": days,
    }


def stats_snapshot_tool(user_id: int, days: int = 7) -> Dict[str, Any]:
    """工具：返回用于语言分析的紧凑统计快照（纯文本/数字）。

    返回字段：
    - total_emotions: 总体情绪分布 dict
    - daily_emotions: 每日情绪分布 dict
    - assessment_result_distribution: 量表结果分布 dict
    - conversations_total: 最近days天对话总次数
    - conversations_daily_counts: 每日对话次数 dict
    """
    data = _compute_stats_data(user_id, days)
    emo = data["emotion_stats"]
    assess = data["assessment_stats"]
    conv = data["conversation_stats"]
    return {
        "days": days,
        "total_emotions": emo.get("total_distribution", {}),
        "daily_emotions": emo.get("daily_distribution", {}),
        "assessment_result_distribution": assess.get("result_distribution", {}),
        "conversations_total": conv.get("total_conversations", 0),
        "conversations_daily_counts": conv.get("daily_counts", {}),
    }


def plot_stats_charts_tool(user_id: int, days: int = 7) -> Any:
    """工具：以暖色系绘制图表，布局与原版一致，返回 matplotlib Figure。"""
    data = _compute_stats_data(user_id, days)
    emotion_stats = data["emotion_stats"]
    assessment_stats = data["assessment_stats"]
    conversation_stats = data["conversation_stats"]

    # 暖色系调色板
    warm_bar_colors = ["#F4A261", "#E76F51", "#E9C46A", "#F28482", "#FFB703"]
    warm_line = "#E76F51"
    warm_pie_colors = ["#FFE0B2", "#FFCC80", "#FFB74D", "#FFA726", "#FB8C00"]

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15, 5))

    emotion_en_map = {
        '焦虑': 'Anxiety',
        '抑郁': 'Depression',
        '愤怒': 'Anger',
        '积极': 'Positive',
        '平静': 'Calm'
    }

    result_en_map = {
        "焦虑水平在正常范围内": "Normal",
        "轻度焦虑": "Mild Anxiety",
        "中度焦虑": "Moderate Anxiety",
        "重度焦虑": "Severe Anxiety"
    }

    # 1. 情绪分布（柱状）
    if emotion_stats['total_distribution']:
        emotions = list(emotion_stats['total_distribution'].keys())
        counts = list(emotion_stats['total_distribution'].values())
        emotions_en = [emotion_en_map.get(e, e) for e in emotions]
        colors = [warm_bar_colors[i % len(warm_bar_colors)] for i in range(len(counts))]
        ax1.bar(emotions_en, counts, color=colors, edgecolor="#8D6E63")
        ax1.set_title('7-Day Emotion Distribution')
        ax1.tick_params(axis='x', rotation=45)
    else:
        ax1.text(0.5, 0.5, 'No Emotion Data', ha='center', va='center')
        ax1.set_axis_off()

    # 2. 评估结果（饼图）
    if assessment_stats['result_distribution']:
        results = list(assessment_stats['result_distribution'].keys())
        counts = list(assessment_stats['result_distribution'].values())
        results_en = [result_en_map.get(r, r) for r in results]
        colors = [warm_pie_colors[i % len(warm_pie_colors)] for i in range(len(counts))]
        ax2.pie(counts, labels=results_en, autopct='%1.1f%%', colors=colors)
        ax2.set_title('Assessment Results Distribution')
    else:
        ax2.text(0.5, 0.5, 'No Assessment Data', ha='center', va='center')
        ax2.set_axis_off()

    # 3. 对话活跃（折线）
    if conversation_stats['daily_counts']:
        dates = list(conversation_stats['daily_counts'].keys())
        counts = list(conversation_stats['daily_counts'].values())
        ax3.plot(dates, counts, marker='o', color=warm_line)
        ax3.set_title('Daily Conversation Count')
        ax3.set_xlabel('Date')
        ax3.set_ylabel('Count')
        ax3.tick_params(axis='x', rotation=45)
    else:
        ax3.text(0.5, 0.5, 'No Conversation Data', ha='center', va='center')
        ax3.set_axis_off()

    plt.tight_layout()
    return fig


def _rule_based_stats_summary(snapshot: Dict[str, Any]) -> str:
    """当模型不可用时的规则化总结与安慰。"""
    total_emotions = snapshot.get("total_emotions", {})
    if total_emotions:
        top_emo = max(total_emotions.items(), key=lambda kv: kv[1])[0]
    else:
        top_emo = "平静"
    conv_total = snapshot.get("conversations_total", 0)
    days = snapshot.get("days", 7)
    lines = [
        "### 使用统计简析",
        f"- 最近{days}天主要情绪：{top_emo}",
        f"- 期间对话次数：{conv_total}",
        "\n### 温暖建议",
        "- 记录每天一个小确幸，睡前复盘1分钟",
        "- 进行3分钟呼吸放松，缓解紧张",
        "- 找到一位可信任的朋友聊聊",
        "- 安排一次短途散步，给自己放个小假",
        "\n你已经很努力了，保持当下的节奏，我们一起慢慢变好。",
    ]
    return "\n".join(lines)


def analyze_stats_by_agent(user_id: int, days: int = 7) -> str:
    """Agent：调用工具获取统计快照，输出简洁分析+安慰（Markdown）。"""
    snapshot = stats_snapshot_tool(user_id=user_id, days=days)
    if CHAT_MDL is None:
        return _rule_based_stats_summary(snapshot)

    agent = ChatAgent(
        system_message=(
            "你是一位温暖、专业的心理支持助理。你可以调用工具获取用户最近统计信息，"
            "请基于工具返回的快照，总结趋势、给出3-5条可执行建议，并以温柔口吻收尾。"
            "避免医学诊断与药物建议，输出简洁 Markdown。"
        ),
        model=CHAT_MDL,
        tools=[stats_snapshot_tool],
        output_language='中文'
    )

    # 指示先调用工具
    user_msg = BaseMessage.make_user_message(
        role_name="用户",
        content=(
            f"请使用 stats_snapshot_tool(user_id={user_id}, days={days}) 获取数据后，再输出：\n"
            "1) 情绪趋势（1-2句）；\n2) 关键观察（最多3点）；\n"
            "3) 温暖建议（3-5条，每条≤25字）；\n4) 鼓励收尾（1-2句）。"
        ),
    )
    try:
        resp = agent.step(user_msg)
        text = resp.msgs[0].content.strip() if getattr(resp, "msgs", None) else ""
        return text or _rule_based_stats_summary(snapshot)
    except Exception:
        return _rule_based_stats_summary(snapshot)


def generate_stats_by_agent(user_id: int, days: int = 7) -> Tuple[Any, str]:
    """对外：返回(暖色系图表, LLM/规则分析文本)。"""
    fig = plot_stats_charts_tool(user_id=user_id, days=days)
    text = analyze_stats_by_agent(user_id=user_id, days=days)
    return fig, text
