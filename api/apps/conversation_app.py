#!/usr/bin/env python
# encoding: utf-8
"""
@file: conversation_app.py
"""
from camel.agents import ChatAgent
from camel.messages import BaseMessage
from camel.types import OpenAIBackendRole

from api.apps.emotion_app import analyze_emotion, save_emotion_record, generate_emotion_chart
from api.db.services.conversation_service import ConversationService
from api.settings import CHAT_MDL
from api.tools.web_search_tools import get_tools, supportive_case_search_tool
from api.tools.mcp_search import get_mcp_search_tools
import os


def process_user_input(current_user, user_input, history: list):
    user_id = current_user['id']
    """处理用户输入并返回响应"""
    emotions = analyze_emotion(user_input)
    save_emotion_record(emotions, user_input, user_id)
    print(f"检测到的情绪: {emotions}")

    # 创建系统消息
    system_message = f"""你是心灵伙伴AI心理健康助手，用第一人称与大学生进行温暖对话。

当前用户情绪：{emotions}

对话指南：
1. 当用户表达负面情绪（焦虑/抑郁/愤怒）且描述具体挫折时，优先调用 supportive_case_search_tool 工具检索相关案例和资源
2. 当用户表达正面情绪（快乐/幸福/满足）且描述具体成就时，可以调用 supportive_case_search_tool 工具检索相关案例和资源
3. 收到检索结果后，按以下结构回复：
   - 先共情安慰（3-5句，轻松幽默）
   - 引用1-3条真实资源（标题+链接）
   - 给出可执行的小建议
   - 最后附"参考来源"列表
4. 语言风格：温暖、轻松、幽默，避免说教
5. 禁止编造链接，必须使用工具返回的真实URL

"""

    # 选择搜索提供方：默认 mcp，如需强制 sdk（zai）可设置 SEARCH_PREFERRED=sdk
    mcp_tools = get_mcp_search_tools()
    preferred = os.environ.get('SEARCH_PREFERRED', 'mcp').lower()
    if preferred == 'sdk':
        tools = get_tools()
    else:
        tools = mcp_tools if mcp_tools else get_tools()
    
    # 创建 ChatAgent（支持工具调用）
    agent = ChatAgent(
        system_message=system_message,
        model=CHAT_MDL,
        tools=tools,
        output_language='中文',
        message_window_size=12
    )

    # 将已有对话历史注入记忆，形成连续上下文
    try:
        for msg in history or []:
            role = msg.get('role')
            content = msg.get('content', '')
            if not content:
                continue
            if role == 'user':
                m = BaseMessage.make_user_message(role_name="用户", content=content)
                agent.update_memory(m, OpenAIBackendRole.USER)
            elif role == 'assistant':
                m = BaseMessage.make_assistant_message(role_name="心灵伙伴AI心理健康助手", content=content)
                agent.update_memory(m, OpenAIBackendRole.ASSISTANT)
    except Exception:
        # 记忆注入失败不阻塞对话
        pass

    # 如为负向情绪，先执行一次确定性的检索，将结果作为上下文提供给模型
    search_context = ""
    negative = {"焦虑", "抑郁", "愤怒"}
    try:
        if any(e in negative for e in emotions):
            search_res = supportive_case_search_tool(
                emotion=emotions[0] if emotions else "平静",
                user_situation=user_input,
                media_preference="auto",
                count=4,
            )
            items = search_res.get("items", [])
            if items:
                lines = ["以下是为你检索到的相关资源："]
                for i, it in enumerate(items, 1):
                    title = it.get("title", "")
                    url = it.get("url", "")
                    snippet = it.get("snippet", "")
                    if title or url:
                        lines.append(f"{i}. {title} | {url}\n摘要：{snippet}")
                search_context = "\n".join(lines)
    except Exception:
        # 检索失败不阻塞对话
        search_context = ""

    # 构造用户消息（把检索结果一并提供）
    content = user_input
    if search_context:
        content = f"{user_input}\n\n[检索结果]\n{search_context}"
    user_message = BaseMessage.make_user_message(role_name="用户", content=content)

    # 调用 agent
    response = agent.step(user_message)
    response_content = response.msgs[0].content if response.msgs else ""

    third_person_phrases = [
        "作为心理咨询师，",
        "作为一名心理咨询师，",
        "作为您的心理健康助手，",
        "作为一个AI助手，",
        "作为心灵伙伴，"
    ]

    for phrase in third_person_phrases:
        response_content = response_content.replace(phrase, "")

    # 保存对话记录到数据库
    ConversationService.save_conversation(user_input, response_content, user_id)

    # 返回新的对话历史和情绪图表
    new_history = history + [
        {"role": "user", "content": user_input},
        {"role": "assistant", "content": response_content}
    ]

    return new_history, generate_emotion_chart()
