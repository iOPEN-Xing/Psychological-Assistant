#!/usr/bin/env python
# encoding: utf-8

import json
from datetime import datetime

import matplotlib.pyplot as plt

from api.db.services.emotion_service import EmotionService
from api.settings import EMOTION_RECORDS, CHAT_MDL
from camel.agents import ChatAgent
from camel.messages import BaseMessage
from api.utils import get_base_config
from api.utils.t_crypt import decrypt_api_key, generate_key


def analyze_emotion(text):
    """分析用户情绪"""
    emotions = {
        '焦虑': ['焦虑', '紧张', '不安', '担心', '压力', '烦恼'],
        '抑郁': ['抑郁', '难过', '消沉', '伤心', '悲伤', '失落'],
        '愤怒': ['生气', '愤怒', '烦躁', '恼火', '不满', '讨厌'],
        '积极': ['开心', '快乐', '高兴', '兴奋', '满足']
    }

    detected_emotions = []
    for emotion, keywords in emotions.items():
        if any(keyword in text for keyword in keywords):
            detected_emotions.append(emotion)

    if detected_emotions:
        return detected_emotions

    # 语义分析兜底：当未匹配到关键词时，尝试用大模型进行情绪分类
    try:
        from openai import OpenAI

        llm_conf = get_base_config("llm")
        if not isinstance(llm_conf, dict):
            return ['平静']

        api_key_conf = llm_conf.get('api_key')
        try:
            api_key = decrypt_api_key(api_key_conf, generate_key())
        except Exception:
            api_key = api_key_conf

        client = OpenAI(api_key=api_key, base_url=llm_conf.get('model_url'))
        model = llm_conf.get('model_type')

        system_prompt = (
            "你是情绪分类器。只从以下标签中返回，一行内中文逗号分隔，无解释："
            "[焦虑, 抑郁, 愤怒, 积极, 平静]。无法判断时返回 平静。"
        )
        user_prompt = f"文本：{text}"

        completion = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.0,
            max_tokens=16,
        )

        content = (completion.choices[0].message.content or '').strip()
        allowed = ['焦虑', '抑郁', '愤怒', '积极', '平静']
        parsed = [label for label in allowed if label in content]
        return parsed if parsed else ['平静']
    except Exception:
        return ['平静']


def save_emotion_record(emotion, user_input, user_id):
    """保存情绪记录"""
    record = {
        'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        'emotion': emotion,
    }
    EMOTION_RECORDS.append(record)
    record['user_input'] = user_input
    # 添加数据库存储
    EmotionService.save_emotion(emotion, user_input, user_id)


def generate_emotion_chart():
    """生成情绪趋势图表"""
    if not EMOTION_RECORDS:
        fig, ax = plt.subplots()
        ax.text(0.5, 0.5, 'No Emotion Data', ha='center', va='center')
        ax.set_axis_off()
        return fig

    emotion_en_map = {
        '焦虑': 'Anxiety',
        '抑郁': 'Depression',
        '愤怒': 'Anger',
        '积极': 'Positive',
        '平静': 'Calm'
    }

    emotion_counts = {}
    for record in EMOTION_RECORDS:
        for emotion in record['emotion']:
            if emotion in emotion_counts:
                emotion_counts[emotion] += 1
            else:
                emotion_counts[emotion] = 1

    fig, ax = plt.subplots()
    labels = list(emotion_counts.keys())
    sizes = list(emotion_counts.values())
    labels_en = [emotion_en_map.get(label, label) for label in labels]

    colors = {
        '焦虑': 'orange',
        '抑郁': 'blue',
        '愤怒': 'red',
        '积极': 'green',
        '平静': 'gray'
    }

    color_list = [colors.get(label, 'gray') for label in labels]
    ax.pie(sizes, labels=labels_en, autopct='%1.1f%%', colors=color_list)
    ax.set_title('Emotion Distribution')

    return fig


def get_all_emotion_records(user_id):
    """
    获取所有的情绪记录，并按照 date, content, emotions 的数组返回，数组里存放着每一个字典。
    """
    records = []
    # 获取所有情绪记录
    emotions = EmotionService.get_recent_all_emotions(user_id)
    for timestamp, emotion_json, user_input in emotions:
        emotions_list = json.loads(emotion_json)
        record = {
            "date": timestamp,
            "content": user_input,
            "emotions": emotions_list
        }
        records.append(record)
    return records


def analyze_recent_diaries(user_id, limit=7):
    """基于最近 N 条情绪日记进行综合分析并生成安慰与建议。

    优先调用已初始化的 CHAT_MDL（CAMEL 模型接口）；若模型不可用则回退到规则生成。
    返回 Markdown 文本。
    """
    try:
        limit = int(limit) if limit is not None else 7
    except Exception:
        limit = 7

    raw_records = EmotionService.get_recent_all_emotions(user_id)
    if not raw_records:
        return "暂无情绪日记记录。"

    # 取最近 N 条（数据库已按时间倒序）
    slice_records = []
    for timestamp, emotion_json, user_input in raw_records[: max(1, limit)]:
        try:
            emos = json.loads(emotion_json) if emotion_json else []
        except Exception:
            emos = []
        slice_records.append({
            "date": timestamp,
            "content": user_input or "",
            "emotions": emos,
        })

    # 构造提示词
    diary_lines = []
    for it in slice_records:
        emo_text = ", ".join(it["emotions"]) if it["emotions"] else ""
        diary_lines.append(f"- {it['date']} | 情绪：{emo_text} | 内容：{it['content']}")

    user_prompt = (
        "请基于以下同一用户最近的情绪日记做一个简明的综合分析，并给出温暖的安慰与3-5条可执行的小建议。\n"
        "要求：\n"
        "1) 概括最近情绪趋势（积极/焦虑/抑郁/愤怒/平静的比例与变化）；\n"
        "2) 提炼主要困扰主题（最多3点）；\n"
        "3) 给出3-5条具体可执行建议，每条≤30字；\n"
        "4) 用第二人称、温暖口吻收尾给出一段安慰话；\n"
        "5) 全文中文，避免医学诊断与药物建议，不夸大承诺；\n"
        "6) 只依据提供的日记做推断，不要编造。\n\n"
        "【日记（按时间从近到远）】\n" + "\n".join(diary_lines)
    )

    # 优先用大模型
    if CHAT_MDL is not None:
        try:
            agent = ChatAgent(
                system_message=(
                    "你是一位温暖且专业的心理支持助理，擅长总结情绪趋势并提出具体、可执行、温和的建议。"
                    "禁止医学诊断或药物建议。输出 Markdown。"
                ),
                model=CHAT_MDL,
                output_language='中文'
            )
            msg = BaseMessage.make_user_message(role_name="用户", content=user_prompt)
            resp = agent.step(msg)
            content = resp.msgs[0].content.strip() if getattr(resp, "msgs", None) else ""
            if content:
                return content
        except Exception:
            # 失败则进入规则兜底
            pass

    # 规则兜底：统计主情绪并给出通用建议
    counts = {}
    for it in slice_records:
        for e in it["emotions"]:
            counts[e] = counts.get(e, 0) + 1
    top_emo = max(counts.items(), key=lambda kv: kv[1])[0] if counts else "平静"

    suggestions = [
        "做3分钟腹式呼吸：吸4秒、停4秒、呼6秒",
        "把担忧写下来，先做最小可执行一步",
        "和可信任的人聊10分钟，获取情感支持",
        "安排一次10分钟散步或拉伸，放松身体",
        "早点休息，保证今晚比平时多休息30分钟",
    ]

    lines = [
        f"**综合分析（规则生成）**",
        f"- 近{len(slice_records)}条记录中，主要情绪：{top_emo}",
        "- 情绪有波动是常态，关键是逐步建立可控的节奏与支持。",
        "\n**安慰与建议**",
    ]
    lines.extend([f"- {s}" for s in suggestions[:4]])
    lines.append("\n你已经很努力了，先照顾好当下的自己，我们一起慢慢来。")
    return "\n".join(lines)
