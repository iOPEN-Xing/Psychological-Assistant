#!/usr/bin/env python
# encoding: utf-8
"""
@file: mcp_search.py
@desc: 通过 MCP 接入智谱 Web Search Prime（无需 SDK）
"""
import os
from typing import List

from loguru import logger

try:
    # CAMEL 提供的 MCP 工具集
    from camel.toolkits.mcp_toolkit import MCPToolkit
except Exception as e:  # pragma: no cover
    MCPToolkit = None  # type: ignore
    logger.error(f"CAMEL MCPToolkit 未可用：{e}")
os.environ["AMAP_API_KEY"] = "d657bf96395fd1f7a31618642a16dc00"
os.environ["BAIDU_MAPS_API_KEY"] = "qV"
os.environ["ZHIPU_API_KEY"] = ""
_MCP_TOOLKIT = None  # 缓存已连接的 toolkit，避免重复握手


def _build_mcp_config_from_env() -> dict:
    """构造 MCP 连接配置（从环境变量读取 API Key）。

    环境变量：ZHIPU_API_KEY
    端点：    https://open.bigmodel.cn/api/mcp/web_search_prime/mcp
    """
    api_key = os.environ.get("ZHIPU_API_KEY")
    if not api_key:
        logger.warning("ZHIPU_API_KEY 未设置，将无法调用智谱 MCP 搜索服务")
        api_key = ""

    return {
        "mcpServers": {
            "web-search-prime": {
                # MCPToolkit 会根据字典自动创建 HTTP 客户端
                "url": "https://open.bigmodel.cn/api/mcp/web_search_prime/mcp",
                "headers": {
                    "Authorization": f"Bearer {api_key}"
                },
            }
        }
    }


def _build_baidu_maps_mcp_config() -> dict:
    """Baidu Maps MCP（命令方式）配置。

    需要在环境中设置 BAIDU_MAPS_API_KEY。
    参考: https://github.com/baidu-maps/mcp
    """
    api_key = os.environ.get("BAIDU_MAPS_API_KEY")
    if not api_key:
        return {}
    return {
        "mcpServers": {
            "baidu-maps": {
                "command": "python",
                "args": ["-m", "mcp_server_baidu_maps"],
                "env": {
                    "BAIDU_MAPS_API_KEY": api_key
                }
            }
        }
    }


def _build_amap_mcp_config() -> dict:
    """仅在显式提供 AMAP_MCP_URL 时，添加 AMap MCP；否则不配置。

    避免对官方 SSE 端点发起不兼容的 HTTP 握手导致 404。
    """
    mcp_url = os.environ.get("AMAP_MCP_URL")
    if not mcp_url:
        return {}
    return {
        "mcpServers": {
            "amap-amap-sse": {
                "url": mcp_url
            }
        }
    }


def get_mcp_search_tools() -> List:
    """返回 MCP 搜索工具列表（FunctionTool 形式）。

    使用方式：将返回的工具列表传入 ChatAgent(tools=...)。
    """
    global _MCP_TOOLKIT

    if MCPToolkit is None:
        logger.error("MCPToolkit 不可用，无法加载 MCP 工具。请确认已安装 camel-ai 依赖。")
        return []

    if _MCP_TOOLKIT is None:
        config_dict = _build_mcp_config_from_env()
        # 合并可选的百度/高德 MCP 配置
        bmap_conf = _build_baidu_maps_mcp_config()
        amap_conf = _build_amap_mcp_config()
        if bmap_conf:
            config_dict.setdefault("mcpServers", {}).update(bmap_conf.get("mcpServers", {}))
        if amap_conf:
            # 合并 mcpServers
            config_dict.setdefault("mcpServers", {}).update(amap_conf.get("mcpServers", {}))
        try:
            _MCP_TOOLKIT = MCPToolkit.create_sync(config_dict=config_dict)
            logger.info("已连接智谱 Web Search Prime MCP 服务器")
            if bmap_conf:
                logger.info("已连接 Baidu Maps MCP 服务器")
            if amap_conf:
                logger.info("已尝试连接高德 AMap MCP 服务器")
        except Exception as e:
            logger.error(f"连接 MCP 失败：{e}")
            return []

    try:
        tools = _MCP_TOOLKIT.get_tools()  # type: ignore[attr-defined]
        logger.info(f"加载 MCP 工具数量：{len(tools)}")
        return tools
    except Exception as e:  # pragma: no cover
        logger.error(f"获取 MCP 工具失败：{e}")
        return []


