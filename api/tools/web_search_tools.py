#!/usr/bin/env python
# encoding: utf-8
"""
@file: web_search_tools.py
@desc: 基于智谱 Z.AI SDK 的联网语义搜索工具（不做本地降级）
"""
import os
from typing import List, Dict, Any

from loguru import logger

os.environ["ZHIPU_API_KEY"] = "37f4f4c3a3064c7fb82a66f82680cb36.x8DKbiZRkKzbQ9Pm"
os.environ["ZAI_CHAT_MODEL"] = "glm-4.6"
# ===== Z.AI SDK 初始化 =====
_zai_client = None


def _get_zai_client():
    """延迟初始化 ZhipuAiClient。

    需要环境变量 ZHIPU_API_KEY。
    """
    global _zai_client
    if _zai_client is not None:
        return _zai_client

    try:
        from zai import ZhipuAiClient  # 仅在需要时导入
    except Exception as e:
        raise RuntimeError(f"无法导入 Z.AI SDK，请确认已安装 zai：{e}")

    api_key = os.environ.get("ZHIPU_API_KEY")
    if not api_key:
        raise RuntimeError("ZHIPU_API_KEY 未设置，无法调用智谱 SDK 联网搜索")

    _zai_client = ZhipuAiClient(api_key=api_key)
    logger.info("Z.AI SDK 客户端初始化完成")
    return _zai_client


def _zai_search_semantic(keyword: str, count: int = 4) -> List[Dict[str, Any]]:
    """使用 Z.AI SDK 发起联网语义搜索，返回 [{url,title,snippet}]。

    优先使用 client.web_search.web_search；若该命名空间不存在，则使用
    chat.completions 的 tools=web_search 形式，并从响应里提取结果。
    """
    client = _get_zai_client()

    # 1) 优先走 web_search 直连接口
    if getattr(client, "web_search", None) is not None:
        logger.info(f"🔍 ZAI web_search | 查询: {keyword[:100]}...")
        resp = client.web_search.web_search(
            search_engine="search_std",
            search_query=keyword,
            count=count,
            search_recency_filter="noLimit",
            content_size="high",
        )
        items = resp.get("search_result", [])
        results: List[Dict[str, Any]] = []
        for item in items[:count]:
            results.append(
                {
                    "url": item.get("url") or item.get("link") or item.get("href") or "",
                    "title": item.get("title") or item.get("name") or "",
                    "snippet": item.get("content") or item.get("snippet") or item.get("description") or "",
                }
            )
        logger.info(f"ZAI web_search 返回 {len(results)} 条")
        return results

    # 2) 兼容：通过 chat.completions 的 tools 调用
    logger.info(f"🔍 ZAI chat.tools:web_search | 查询: {keyword[:100]}...")
    resp = client.chat.completions.create(
        model=os.environ.get("ZAI_CHAT_MODEL", "glm-4.6"),
        messages=[
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": f"web search for: {keyword}"},
        ],
        tools=[
            {
                "type": "web_search",
                "web_search": {
                    "search_query": keyword,
                    "search_result": True,
                },
            }
        ],
        temperature=0.3,
        max_tokens=1024,
    )

    # 不同版本 SDK 返回结构可能不同，这里尽可能鲁棒地提取
    data = resp if isinstance(resp, dict) else getattr(resp, "__dict__", {})
    if not data:
        try:
            data = resp.model_dump()  # pydantic 风格
        except Exception:
            pass

    results: List[Dict[str, Any]] = []

    # 可能出现在 data["tool_outputs"]
    tool_outputs = data.get("tool_outputs") or data.get("tools_output") or []
    for out in tool_outputs:
        url = out.get("url") or ""
        title = out.get("title") or ""
        snippet = out.get("snippet") or out.get("content") or ""
        if url or title or snippet:
            results.append({"url": url, "title": title, "snippet": snippet})
    if results:
        logger.info(f"ZAI tools:web_search 返回 {len(results)} 条")
        return results[:count]

    # 兜底：返回空列表（不做非 SDK 降级）
    logger.warning("ZAI tools:web_search 未解析到结果。返回空列表。")
    return []


def web_search_tool(query: str) -> List[Dict[str, Any]]:
    """根据查询词进行网络搜索，返回结果列表。

    Args:
        query: 搜索关键词或查询语句

    Returns:
        结果列表，每项包含 url（链接）、title（标题）、snippet（摘要）
    
    """
    return _zai_search_semantic(query)


def return_final_outline_tool(outline: str, source_urls: List[str]) -> Dict[str, Any]:
    """提交最终大纲以及引用来源 URL 列表。
    
    Args:
        outline: 大纲文本内容
        source_urls: 引用的URL列表
    
    Returns:
        包含大纲和来源的字典
    """
    return {"outline": outline, "source_urls": source_urls}


def supportive_case_search_tool(
    emotion: str,
    user_situation: str,
    media_preference: str = "video",
    count: int = 4,
) -> Dict[str, Any]:
    """基于情绪与用户情境，检索相关的安慰性案例和资源。
    
    Args:
        emotion: 用户当前情绪标签，如"焦虑"、"抑郁"、"愤怒"等
        user_situation: 用户描述的完整情境，例如"我的实验失败了"
        media_preference: 优先媒体类型，可选 "auto"（自动）、"video"（视频）、"article"（文章），默认"auto"
        count: 返回结果数量上限，默认4条
    
    Returns:
        字典，包含 semantic_query（使用的查询）和 items（结果列表，每项含url/title/snippet）
    
    示例：
        supportive_case_search_tool(
            emotion="焦虑",
            user_situation="我的计算机实验失败了",
            media_preference="auto"
        )
    """
    logger.info(f"🎯 supportive_case_search_tool 被调用 | 情绪: {emotion} | 情境: {user_situation[:50]}...")
    
    # 构造语义化查询，传给智谱让其自行理解
    semantic_query = (
        f"用户说：'{user_situation}'，当前情绪为{emotion}。"
        f"请检索相关的心理调适案例、成功转折故事或安慰资源或鼓励资源"
    )
    
    # 媒体倾向提示
    if media_preference == "video":
        semantic_query += "，优先视频内容（如B站、抖音）"
    elif media_preference == "article":
        semantic_query += "，优先文章或指南"
    
    logger.info(f"📝 构造的语义查询: {semantic_query}")
    results = _zai_search_semantic(semantic_query, count=count)
    return {"semantic_query": semantic_query, "items": results}


def get_tools() -> List:
    """返回可被 CAMEL ChatAgent 注册的工具列表。

    CAMEL 会自动将可调用对象适配为 FunctionTool。
    """
    return [web_search_tool, return_final_outline_tool, supportive_case_search_tool]


