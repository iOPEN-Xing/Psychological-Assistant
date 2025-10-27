#!/usr/bin/env python
# encoding: utf-8
"""
@file: amap_rest_tools.py
@desc: 基于高德 Web 服务 REST API 的附近 POI 与轻量行程规划工具

环境变量：
  - AMAP_API_KEY：高德 Web 服务密钥（必填）

提供两个 ChatAgent 工具：
  1) amap_nearby_poi(lat, lng, keywords, radius)
  2) amap_relax_plan(lat, lng, duration, budget)
"""
import os
import json
import math
from typing import List, Dict, Any, Optional

from loguru import logger
import urllib.parse
import urllib.request


AMAP_KEY = os.environ.get("AMAP_API_KEY", "d657bf96395fd1f7a31618642a16dc00")


def _http_get(url: str, params: Dict[str, Any], timeout: int = 10) -> Dict[str, Any]:
    qs = urllib.parse.urlencode(params)
    full_url = f"{url}?{qs}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="ignore")
        try:
            return json.loads(text)
        except Exception:
            logger.warning("AMap response is not JSON, return raw text")
            return {"raw": text}


def amap_nearby_poi(lat: float, lng: float, keywords: str = "美食|咖啡|景点|公园|书店", radius: int = 2000) -> List[Dict[str, Any]]:
    """搜索附近 POI。

    Args:
        lat: 纬度
        lng: 经度
        keywords: 关键词，支持多个用 | 分隔
        radius: 搜索半径(米)，默认 2000

    Returns:
        列表：[{name,address,location,url,type}]（最多 10 条）
    """
    if not AMAP_KEY:
        raise RuntimeError("AMAP_API_KEY 未设置")

    location = f"{lng},{lat}"
    params = {
        "key": AMAP_KEY,
        "location": location,
        "keywords": keywords,
        "types": "餐饮服务|风景名胜|休闲服务|体育休闲服务|住宿服务",
        "radius": radius,
        "sortrule": "distance",
        "output": "JSON",
        "page": 1,
        "offset": 10,
    }
    data = _http_get("https://restapi.amap.com/v3/place/around", params)
    pois = []
    for item in data.get("pois", [])[:10]:
        pois.append(
            {
                "name": item.get("name", ""),
                "address": item.get("address", ""),
                "location": item.get("location", ""),
                "url": f"https://www.amap.com/place/{item.get('id','')}",
                "type": item.get("type", ""),
                "distance": item.get("distance", ""),
            }
        )
    logger.info(f"AMap nearby POI -> {len(pois)} items")
    return pois


def _parse_location(loc: str) -> Optional[Dict[str, float]]:
    try:
        lng_str, lat_str = loc.split(",")
        return {"lng": float(lng_str), "lat": float(lat_str)}
    except Exception:
        return None


def _estimate_walk_minutes(dist_m: float) -> int:
    # 70 米/分钟 近似
    return max(1, int(math.ceil(dist_m / 70.0)))


def amap_relax_plan(lat: float, lng: float, duration: str = "halfday", budget: str = "mid") -> Dict[str, Any]:
    """生成半天/一晚的轻量放松行程。

    策略：
      - 先搜：咖啡/甜品、美食、景点/公园，按距离近排序各取 1-2 个
      - 路线顺序：咖啡/甜品 -> 景点/公园 -> 美食（或 夜间：美食 -> 散步）
      - 调用路线接口估算步行时间

    Returns:
      { "stops": [{name,address,url,stay,walk_minutes}], "total_estimate": {...} }
    """
    pois_coffee = amap_nearby_poi(lat, lng, keywords="咖啡|甜品", radius=2000)[:2]
    pois_park = amap_nearby_poi(lat, lng, keywords="公园|景点|步道|河堤", radius=3000)[:2]
    pois_food = amap_nearby_poi(lat, lng, keywords="美食|小吃|面馆|烧烤", radius=2000)[:2]

    # 选择顺序
    if duration == "evening":
        chain = [pois_food[:1], pois_park[:1], pois_food[1:2] or pois_coffee[:1]]
    else:
        chain = [pois_coffee[:1], pois_park[:1], pois_food[:1]]

    def _route_time(a_loc: str, b_loc: str) -> int:
        a = _parse_location(a_loc)
        b = _parse_location(b_loc)
        if not a or not b:
            return 10
        params = {
            "key": AMAP_KEY,
            "origin": f"{a['lng']},{a['lat']}",
            "destination": f"{b['lng']},{b['lat']}",
        }
        data = _http_get("https://restapi.amap.com/v3/direction/walking", params)
        try:
            route = data["route"]["paths"][0]
            dist_m = float(route.get("distance", 800))
            return _estimate_walk_minutes(dist_m)
        except Exception:
            return 12

    stops: List[Dict[str, Any]] = []
    last_loc = f"{lng},{lat}"
    for bucket in chain:
        if not bucket:
            continue
        poi = bucket[0]
        walk_min = _route_time(last_loc, poi.get("location", ""))
        stay_min = 45 if "咖啡" in poi.get("type", "") else 60
        stops.append(
            {
                "name": poi.get("name", ""),
                "address": poi.get("address", ""),
                "url": poi.get("url", ""),
                "stay": stay_min,
                "walk_minutes": walk_min,
            }
        )
        last_loc = poi.get("location", last_loc)

    total_walk = sum(s.get("walk_minutes", 0) for s in stops)
    total_stay = sum(s.get("stay", 0) for s in stops)

    return {
        "stops": stops,
        "total_estimate": {
            "walk_minutes": total_walk,
            "stay_minutes": total_stay,
            "duration": duration,
            "budget": budget,
        },
    }


def get_amap_rest_tools() -> List:
    return [amap_nearby_poi, amap_relax_plan]


