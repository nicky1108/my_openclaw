"""
skills/notion/tools.py — Notion Skill 工具实现

通过 Notion API 操作 Notion 工作区。
支持页面、数据库、块等操作。

前置要求：
  - 创建 Notion Integration: https://www.notion.so/my-integrations
  - 设置环境变量: NOTION_API_KEY=secret_xxx
"""

import json
import logging
import os
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)

# Notion API 基础 URL
NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


# ── 辅助函数 ────────────────────────────────────────────────────────────────

def _get_api_key() -> Optional[str]:
    """获取 Notion API Key"""
    return os.getenv("NOTION_API_KEY") or os.getenv("NOTION_TOKEN")


async def _notion_request(method: str, endpoint: str, data: dict = None) -> dict:
    """发送 Notion API 请求"""
    api_key = _get_api_key()
    if not api_key:
        return {"success": False, "error": "未配置 NOTION_API_KEY 环境变量"}

    try:
        import httpx
        url = f"{NOTION_API_BASE}{endpoint}"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        }

        async with httpx.AsyncClient(timeout=30) as client:
            if method == "GET":
                response = await client.get(url, headers=headers, params=data)
            elif method == "POST":
                response = await client.post(url, headers=headers, json=data)
            elif method == "PATCH":
                response = await client.patch(url, headers=headers, json=data)
            else:
                return {"success": False, "error": f"不支持的 HTTP 方法: {method}"}

            if response.status_code in (200, 201):
                return {"success": True, "data": response.json()}
            else:
                return {
                    "success": False,
                    "error": f"API 错误 ({response.status_code}): {response.text}"
                }

    except Exception as e:
        return {"success": False, "error": str(e)}


def _build_block_content(text: str, block_type: str = "paragraph") -> dict:
    """构建块内容"""
    return {
        "type": block_type,
        block_type: {
            "rich_text": [{"type": "text", "text": {"content": text}}]
        }
    }


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def notion_search_handler(params: dict) -> dict:
    """搜索 Notion 页面和数据库"""
    query = params.get("query", "")
    filter_type = params.get("filter", "")  # page, database

    search_body = {"query": query, "page_size": 20}
    if filter_type:
        search_body["filter"] = {"property": "object", "value": filter_type}

    result = await _notion_request("POST", "/search", search_body)

    if result["success"]:
        results = result["data"].get("results", [])
        items = []
        for item in results:
            obj_type = item.get("object")
            if obj_type == "page":
                items.append({
                    "id": item.get("id"),
                    "type": "page",
                    "title": item.get("properties", {}).get("title", {}).get("title", [{}])[0].get("plain_text", "无标题"),
                    "url": item.get("url"),
                    "parent": item.get("parent", {}).get("database_id") or item.get("parent", {}).get("page_id"),
                })
            elif obj_type == "database":
                items.append({
                    "id": item.get("id"),
                    "type": "database",
                    "title": item.get("title", [{}])[0].get("plain_text", "无标题"),
                    "url": item.get("url"),
                })

        return {
            "success": True,
            "data": {
                "query": query,
                "total": len(items),
                "results": items
            }
        }
    return result


async def notion_get_page_handler(params: dict) -> dict:
    """获取页面内容和属性"""
    page_id = params.get("page_id", "")

    if not page_id:
        return {"success": False, "error": "缺少 page_id 参数"}

    # 获取页面属性
    page_result = await _notion_request("GET", f"/pages/{page_id}")
    if not page_result["success"]:
        return page_result

    # 获取页面内容块
    blocks_result = await _notion_request("GET", f"/blocks/{page_id}/children")

    page_data = page_result["data"]
    blocks = blocks_result.get("data", {}).get("results", []) if blocks_result["success"] else []

    # 提取文本内容
    content_parts = []
    for block in blocks:
        block_type = block.get("type")
        if block_type and block_type in block:
            rich_text = block[block_type].get("rich_text", [])
            text = "".join([t.get("plain_text", "") for t in rich_text])
            if text:
                content_parts.append(f"[{block_type}] {text}")

    return {
        "success": True,
        "data": {
            "id": page_data.get("id"),
            "title": page_data.get("properties", {}).get("title", {}).get("title", [{}])[0].get("plain_text", "无标题"),
            "url": page_data.get("url"),
            "created_time": page_data.get("created_time"),
            "last_edited_time": page_data.get("last_edited_time"),
            "content_preview": "\n".join(content_parts[:20]),  # 最多 20 个块
            "block_count": len(blocks),
        }
    }


async def notion_create_page_handler(params: dict) -> dict:
    """创建新页面"""
    parent_id = params.get("parent_id", "")
    title = params.get("title", "新页面")
    content = params.get("content", "")

    if not parent_id:
        return {"success": False, "error": "缺少 parent_id 参数（页面 ID 或数据库 ID）"}

    # 判断 parent 类型
    if parent_id.startswith("db_") or "-" not in parent_id:
        # 数据库条目
        page_body = {
            "parent": {"database_id": parent_id},
            "properties": {
                "Name": {"title": [{"text": {"content": title}}]}
            }
        }
    else:
        # 页面子页面
        page_body = {
            "parent": {"page_id": parent_id},
            "properties": {
                "title": [{"text": {"content": title}}]
            }
        }

    result = await _notion_request("POST", "/pages", page_body)

    if result["success"]:
        page = result["data"]
        new_page_id = page.get("id")

        # 如果有内容，添加块
        if content and new_page_id:
            block = _build_block_content(content)
            await _notion_request("PATCH", f"/blocks/{new_page_id}/children", {
                "children": [block]
            })

        return {
            "success": True,
            "data": {
                "id": new_page_id,
                "title": title,
                "url": page.get("url"),
                "message": f"页面已创建: {page.get('url')}"
            }
        }
    return result


async def notion_update_page_handler(params: dict) -> dict:
    """更新页面属性"""
    page_id = params.get("page_id", "")
    title = params.get("title")
    properties = params.get("properties", {})

    if not page_id:
        return {"success": False, "error": "缺少 page_id 参数"}

    update_body = {"properties": {}}

    if title:
        update_body["properties"]["title"] = [{"text": {"content": title}}]

    for key, value in properties.items():
        if isinstance(value, str):
            update_body["properties"][key] = {"rich_text": [{"text": {"content": value}}]}
        elif isinstance(value, list):
            update_body["properties"][key] = {"multi_select": [{"name": v} for v in value]}
        elif isinstance(value, bool):
            update_body["properties"][key] = {"checkbox": value}
        else:
            update_body["properties"][key] = {"number": value}

    result = await _notion_request("PATCH", f"/pages/{page_id}", update_body)

    if result["success"]:
        return {
            "success": True,
            "data": {
                "id": page_id,
                "message": "页面已更新"
            }
        }
    return result


async def notion_query_db_handler(params: dict) -> dict:
    """查询数据库"""
    database_id = params.get("database_id", "")
    filter_conditions = params.get("filter", {})
    sorts = params.get("sorts", [])
    page_size = params.get("page_size", 10)

    if not database_id:
        return {"success": False, "error": "缺少 database_id 参数"}

    query_body = {"page_size": page_size}
    if filter_conditions:
        query_body["filter"] = filter_conditions
    if sorts:
        query_body["sorts"] = sorts

    result = await _notion_request("POST", f"/databases/{database_id}/query", query_body)

    if result["success"]:
        results = result["data"].get("results", [])
        items = []
        for item in results:
            props = item.get("properties", {})
            # 尝试提取标题
            title = ""
            for prop_name, prop_value in props.items():
                if prop_value.get("type") == "title":
                    title = prop_value.get("title", [{}])[0].get("plain_text", "")
                    break

            items.append({
                "id": item.get("id"),
                "title": title,
                "url": item.get("url"),
                "properties": {k: str(v)[:100] for k, v in props.items()}  # 简化属性显示
            })

        return {
            "success": True,
            "data": {
                "database_id": database_id,
                "total": len(items),
                "has_more": result["data"].get("has_more", False),
                "results": items
            }
        }
    return result


async def notion_create_db_item_handler(params: dict) -> dict:
    """创建数据库条目"""
    database_id = params.get("database_id", "")
    title = params.get("title", "")
    properties = params.get("properties", {})

    if not database_id:
        return {"success": False, "error": "缺少 database_id 参数"}

    # 构建属性
    props = {}
    if title:
        props["Name"] = {"title": [{"text": {"content": title}}]}

    for key, value in properties.items():
        if isinstance(value, str):
            props[key] = {"rich_text": [{"text": {"content": value}}]}
        elif isinstance(value, list):
            props[key] = {"multi_select": [{"name": v} for v in value]}
        elif isinstance(value, bool):
            props[key] = {"checkbox": value}
        else:
            props[key] = {"number": value}

    page_body = {
        "parent": {"database_id": database_id},
        "properties": props
    }

    result = await _notion_request("POST", "/pages", page_body)

    if result["success"]:
        page = result["data"]
        return {
            "success": True,
            "data": {
                "id": page.get("id"),
                "title": title,
                "url": page.get("url"),
                "message": f"数据库条目已创建: {page.get('url')}"
            }
        }
    return result


async def notion_append_blocks_handler(params: dict) -> dict:
    """向页面添加内容块"""
    page_id = params.get("page_id", "")
    blocks = params.get("blocks", [])

    if not page_id:
        return {"success": False, "error": "缺少 page_id 参数"}
    if not blocks:
        return {"success": False, "error": "缺少 blocks 参数"}

    # 构建 Notion 块格式
    notion_blocks = []
    for block in blocks:
        block_type = block.get("type", "paragraph")
        text = block.get("text", "")
        notion_blocks.append(_build_block_content(text, block_type))

    result = await _notion_request("PATCH", f"/blocks/{page_id}/children", {
        "children": notion_blocks
    })

    if result["success"]:
        return {
            "success": True,
            "data": {
                "page_id": page_id,
                "added_blocks": len(notion_blocks),
                "message": f"已添加 {len(notion_blocks)} 个内容块"
            }
        }
    return result


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "notion_search": notion_search_handler,
    "notion_get_page": notion_get_page_handler,
    "notion_create_page": notion_create_page_handler,
    "notion_update_page": notion_update_page_handler,
    "notion_query_db": notion_query_db_handler,
    "notion_create_db_item": notion_create_db_item_handler,
    "notion_append_blocks": notion_append_blocks_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "notion_search",
        "description": "搜索 Notion 页面和数据库。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "filter": {"type": "string", "description": "筛选类型：page 或 database"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "notion_get_page",
        "description": "获取 Notion 页面的内容和属性。",
        "parameters": {
            "properties": {
                "page_id": {"type": "string", "description": "页面 ID"}
            },
            "required": ["page_id"]
        }
    },
    {
        "name": "notion_create_page",
        "description": "创建新的 Notion 页面。",
        "parameters": {
            "properties": {
                "parent_id": {"type": "string", "description": "父页面 ID 或数据库 ID"},
                "title": {"type": "string", "description": "页面标题"},
                "content": {"type": "string", "description": "页面内容"}
            },
            "required": ["parent_id", "title"]
        }
    },
    {
        "name": "notion_update_page",
        "description": "更新 Notion 页面属性。",
        "parameters": {
            "properties": {
                "page_id": {"type": "string", "description": "页面 ID"},
                "title": {"type": "string", "description": "新标题"},
                "properties": {"type": "object", "description": "其他属性"}
            },
            "required": ["page_id"]
        }
    },
    {
        "name": "notion_query_db",
        "description": "查询 Notion 数据库。",
        "parameters": {
            "properties": {
                "database_id": {"type": "string", "description": "数据库 ID"},
                "filter": {"type": "object", "description": "筛选条件"},
                "sorts": {"type": "array", "description": "排序规则"},
                "page_size": {"type": "integer", "description": "返回数量（默认 10）"}
            },
            "required": ["database_id"]
        }
    },
    {
        "name": "notion_create_db_item",
        "description": "创建 Notion 数据库条目。",
        "parameters": {
            "properties": {
                "database_id": {"type": "string", "description": "数据库 ID"},
                "title": {"type": "string", "description": "条目标题"},
                "properties": {"type": "object", "description": "其他属性"}
            },
            "required": ["database_id", "title"]
        }
    },
    {
        "name": "notion_append_blocks",
        "description": "向 Notion 页面添加内容块。",
        "parameters": {
            "properties": {
                "page_id": {"type": "string", "description": "页面 ID"},
                "blocks": {"type": "array", "description": "内容块列表，每项包含 type 和 text"}
            },
            "required": ["page_id", "blocks"]
        }
    },
]
