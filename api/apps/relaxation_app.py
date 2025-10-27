#!/usr/bin/env python
# encoding: utf-8
"""
@file: relaxation_app.py
@desc: 放松训练-智能规划（LLM 语义分析 + MCP 地图工具）
"""
from typing import Dict, List, Tuple, Optional
import os
from camel.agents import ChatAgent
from camel.messages import BaseMessage

from api.settings import CHAT_MDL
from api.tools.mcp_search import get_mcp_search_tools
os.environ["BAIDU_MAPS_API_KEY"] = os.environ.get("BAIDU_MAPS_API_KEY", "")

def _intent_and_keywords(text: str) -> Tuple[str, str]:
    """使用 LLM 进行意图识别，返回 (intent, keywords)。

    intent ∈ {"food","relax","sport"}
    keywords 是用于地图检索的 OR 关键词，例如 "美食|咖啡"、"足浴|按摩|SPA"、"健身|球馆|体育馆"。
    """
    intent_map = {
        "food": "美食|餐厅|小吃|咖啡",
        # 足疗/修脚/足部保健/汗蒸 也归为 relax
        "relax": "足浴|足疗|修脚|按摩|推拿|SPA|汗蒸|网吧|KTV|休闲",
        "sport": "健身|球馆|体育馆|羽毛球|篮球|游泳|网球|乒乓",
    }

    # 简化：用规则先兜底；需要更强语义可改为 ChatAgent 判别
    lc = (text or "").lower()
    if any(k in lc for k in ["吃", "餐", "饭", "美食", "咖啡", "餐厅"]):
        return "food", intent_map["food"]
    if any(k in lc for k in ["足浴", "足疗", "修脚", "按按脚", "按摩", "推拿", "spa", "放松", "网吧", "休闲", "泡脚", "汗蒸"]):
        return "relax", intent_map["relax"]
    if any(k in lc for k in ["运动", "健身", "球", "体育", "游泳"]):
        return "sport", intent_map["sport"]
    # 默认食物
    return "food", intent_map["food"]


def plan_relaxation(current_user: Dict, user_text: str, lat: float = None, lng: float = None, location_text: Optional[str] = None) -> str:
    """主入口：根据用户自然语言与定位，调用地图工具进行规划并返回文本。
    """
    intent, keywords = _intent_and_keywords(user_text)

    tools = get_mcp_search_tools()
    agent = ChatAgent(
        system_message=(
            "你是放松规划助理。收到用户需求后：\n"
            "- 若提供了文字地址/城市（location_text），先调用 map_geocode 将其转换为经纬度；精度不足可在 map_search_places 中使用 region 辅助检索。\n"
            "- 如果提供了经纬度，请严格使用 location='经度,纬度'(lng,lat) 顺序，并以 radius=3000 开始搜索；无结果则递增到5000 重试。\n"
            "- 若既无经纬度也无文字地址，请先调用 map_ip_location 获取经纬度或城市，再继续。\n"
            "- 使用 map_search_places 检索候选；必要时调用 map_place_details 获取电话/营业时间/评分。\n"
            "- 使用 map_directions 估算步行时间；如是户外活动，可调用 map_weather 校验天气。\n"
            "- 只选择距离最近的 TOP3 个结果（若不足3条则全部返回），并给出名称、地址/链接、步行时间。\n"
            "- 严禁编造，所有事实均来自工具返回。"
        ),
        model=CHAT_MDL,
        tools=tools,
        output_language='中文'
    )

    # 构造用户消息（显式给出 lng,lat / location_text 以减少歧义）
    if lat is not None and lng is not None:
        location_lnglat = f"{lng},{lat}"
        loc_text = f"lnglat={location_lnglat} (顺序:经度,纬度)"
    else:
        location_lnglat = ""
        loc_text = "未知"
    msg = BaseMessage.make_user_message(
        role_name="用户",
        content=(
            f"需求: {user_text}\n"
            f"意图: {intent}\n关键词: {keywords}\n"
            f"定位: {loc_text}\n"
            f"文字地址: {location_text or ''}\n"
            "如果有 location_text 请先 map_geocode；若有 lnglat 可直接用于 map_search_places.location；radius 优先 3000，无结果则 5000。"
        ),
    )

    try:
        resp = agent.step(msg)
        return resp.msg.content if resp.msgs else "暂未找到合适的放松地点，换个关键词再试试。"
    except Exception:
        # 降级策略：只允许一次 map_search_places 调用，并要求返回 TOP3 文本清单
        safe_agent = ChatAgent(
            system_message=(
                "你是放松规划助理（安全模式）。\n"
                "仅调用一次 map_search_places 获取候选，location 优先使用经 geocode 的结果或给定经纬度，radius=3000；\n"
                "然后直接输出距离最近的 TOP3 文本清单（名称+地址/链接+步行时间），不要再调用其他工具。\n"
                "返回中文。"
            ),
            model=CHAT_MDL,
            tools=tools,
            output_language='中文'
        )
        try:
            safe_resp = safe_agent.step(msg)
            return safe_resp.msg.content if safe_resp.msgs else "暂未找到合适的放松地点，换个关键词再试试。"
        except Exception:
            return "抱歉，定位或检索出现异常。请换个地址/关键词或稍后重试。"


