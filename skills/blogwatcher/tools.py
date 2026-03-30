"""
skills/blogwatcher/tools.py — RSS/博客监控工具

订阅和管理 RSS 源，获取最新文章。
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Optional
import hashlib

logger = logging.getLogger(__name__)

# 订阅数据存储路径
SUBSCRIPTIONS_FILE = "data/rss_subscriptions.json"
ARTICLES_CACHE_DIR = "data/rss_cache"


def _load_subscriptions() -> dict:
    """加载订阅数据"""
    if os.path.exists(SUBSCRIPTIONS_FILE):
        try:
            with open(SUBSCRIPTIONS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"subscriptions": {}}


def _save_subscriptions(data: dict):
    """保存订阅数据"""
    os.makedirs(os.path.dirname(SUBSCRIPTIONS_FILE), exist_ok=True)
    with open(SUBSCRIPTIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


async def _fetch_feed(url: str) -> tuple[bool, dict]:
    """获取 RSS 源"""
    try:
        import feedparser

        def _parse():
            feed = feedparser.parse(url)
            return feed

        loop = asyncio.get_event_loop()
        feed = await loop.run_in_executor(None, _parse)

        if feed.bozo and not feed.entries:
            return False, {"error": f"无法解析 RSS 源: {feed.bozo_exception}"}

        entries = []
        for entry in feed.entries[:20]:
            entries.append({
                "title": entry.get("title", "无标题"),
                "link": entry.get("link", ""),
                "published": entry.get("published", ""),
                "summary": entry.get("summary", "")[:500] if entry.get("summary") else "",
                "author": entry.get("author", ""),
                "id": entry.get("id", entry.get("link", "")),
            })

        feed_info = {
            "title": feed.feed.get("title", "Unknown"),
            "link": feed.feed.get("link", ""),
            "description": feed.feed.get("description", ""),
            "entries": entries,
            "etag": feed.get("etag", ""),
            "modified": feed.get("modified", ""),
        }

        return True, feed_info
    except ImportError:
        return False, {"error": "feedparser 未安装，请运行: pip install feedparser"}
    except Exception as e:
        return False, {"error": str(e)}


async def rss_subscribe_handler(params: dict) -> dict:
    """订阅 RSS 源"""
    url = params.get("url")
    name = params.get("name")
    category = params.get("category", "default")

    if not url:
        return {"success": False, "error": "缺少 RSS 源 URL (url)"}

    # 获取源信息
    success, feed_data = await _fetch_feed(url)
    if not success:
        return {"success": False, "error": feed_data.get("error", "无法获取 RSS 源")}

    # 使用源标题作为名称
    if not name:
        name = feed_data.get("title", "未命名源")

    # 加载并保存订阅
    data = _load_subscriptions()

    # 生成 ID
    sub_id = hashlib.md5(url.encode()).hexdigest()[:8]

    data["subscriptions"][sub_id] = {
        "id": sub_id,
        "url": url,
        "name": name,
        "category": category,
        "title": feed_data.get("title", name),
        "link": feed_data.get("link", ""),
        "description": feed_data.get("description", ""),
        "last_checked": datetime.now().isoformat(),
        "last_entry": feed_data["entries"][0] if feed_data["entries"] else None,
        "etag": feed_data.get("etag", ""),
    }

    _save_subscriptions(data)

    return {
        "success": True,
        "data": {
            "id": sub_id,
            "name": name,
            "title": feed_data.get("title", name),
            "url": url,
            "entry_count": len(feed_data.get("entries", [])),
            "message": f"已订阅: {name}"
        }
    }


async def rss_unsubscribe_handler(params: dict) -> dict:
    """取消订阅"""
    sub_id = params.get("id")
    name = params.get("name")

    data = _load_subscriptions()

    if sub_id:
        if sub_id not in data["subscriptions"]:
            return {"success": False, "error": f"订阅不存在: {sub_id}"}
        removed = data["subscriptions"].pop(sub_id)
        _save_subscriptions(data)
        return {
            "success": True,
            "data": {
                "removed": removed,
                "message": f"已取消订阅: {removed.get('name', sub_id)}"
            }
        }
    elif name:
        # 按名称查找
        found_id = None
        for sid, sub in data["subscriptions"].items():
            if sub.get("name") == name or sub.get("title") == name:
                found_id = sid
                break
        if found_id:
            removed = data["subscriptions"].pop(found_id)
            _save_subscriptions(data)
            return {
                "success": True,
                "data": {
                    "removed": removed,
                    "message": f"已取消订阅: {name}"
                }
            }
        return {"success": False, "error": f"未找到订阅: {name}"}

    return {"success": False, "error": "请提供订阅 ID 或名称"}


async def rss_list_handler(params: dict) -> dict:
    """列出所有订阅"""
    data = _load_subscriptions()
    category = params.get("category")

    subscriptions = []
    for sub_id, sub in data["subscriptions"].items():
        if category and sub.get("category") != category:
            continue
        subscriptions.append({
            "id": sub_id,
            "name": sub.get("name", ""),
            "title": sub.get("title", ""),
            "url": sub.get("url", ""),
            "category": sub.get("category", "default"),
            "last_checked": sub.get("last_checked", ""),
        })

    return {
        "success": True,
        "data": {
            "subscriptions": subscriptions,
            "count": len(subscriptions)
        }
    }


async def rss_fetch_handler(params: dict) -> dict:
    """获取最新文章"""
    sub_id = params.get("id")
    name = params.get("name")
    url = params.get("url")
    limit = params.get("limit", 10)

    # 获取 URL
    if not url:
        data = _load_subscriptions()
        if sub_id and sub_id in data["subscriptions"]:
            url = data["subscriptions"][sub_id].get("url")
        elif name:
            for sub in data["subscriptions"].values():
                if sub.get("name") == name or sub.get("title") == name:
                    url = sub.get("url")
                    break

    if not url:
        return {"success": False, "error": "请提供 RSS 源 URL、订阅 ID 或名称"}

    success, feed_data = await _fetch_feed(url)
    if not success:
        return {"success": False, "error": feed_data.get("error", "无法获取 RSS 源")}

    entries = feed_data.get("entries", [])[:limit]

    # 更新最后检查时间
    data = _load_subscriptions()
    for sid, sub in data["subscriptions"].items():
        if sub.get("url") == url:
            sub["last_checked"] = datetime.now().isoformat()
            if entries:
                sub["last_entry"] = entries[0]
            break
    _save_subscriptions(data)

    return {
        "success": True,
        "data": {
            "title": feed_data.get("title", ""),
            "url": url,
            "entries": entries,
            "count": len(entries)
        }
    }


async def rss_check_updates_handler(params: dict) -> dict:
    """检查所有订阅的更新"""
    data = _load_subscriptions()

    updates = []
    for sub_id, sub in data["subscriptions"].items():
        url = sub.get("url")
        if not url:
            continue

        success, feed_data = await _fetch_feed(url)
        if not success:
            continue

        # 检查是否有新文章
        last_entry = sub.get("last_entry", {})
        current_first = feed_data["entries"][0] if feed_data["entries"] else None

        new_entries = []
        if current_first and current_first.get("id") != last_entry.get("id"):
            # 找出新文章
            last_id = last_entry.get("id", last_entry.get("link", ""))
            for entry in feed_data["entries"]:
                if entry.get("id") == last_id or entry.get("link") == last_id:
                    break
                new_entries.append(entry)

        # 更新订阅信息
        sub["last_checked"] = datetime.now().isoformat()
        if current_first:
            sub["last_entry"] = current_first

        if new_entries:
            updates.append({
                "id": sub_id,
                "name": sub.get("name", ""),
                "title": sub.get("title", ""),
                "new_count": len(new_entries),
                "new_entries": new_entries[:5]
            })

    _save_subscriptions(data)

    return {
        "success": True,
        "data": {
            "updates": updates,
            "total_new": sum(u["new_count"] for u in updates),
            "checked": len(data["subscriptions"])
        }
    }


async def rss_read_handler(params: dict) -> dict:
    """读取文章内容"""
    url = params.get("url")

    if not url:
        return {"success": False, "error": "缺少文章 URL (url)"}

    try:
        import httpx

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url, follow_redirects=True)
            response.raise_for_status()

            # 简单提取正文
            content = response.text

            # 提取标题
            import re
            title_match = re.search(r"<title[^>]*>([^<]+)</title>", content, re.I)
            title = title_match.group(1) if title_match else "无标题"

            # 提取正文（简单处理）
            # 移除 script 和 style
            content = re.sub(r"<script[^>]*>.*?</script>", "", content, flags=re.S | re.I)
            content = re.sub(r"<style[^>]*>.*?</style>", "", content, flags=re.S | re.I)
            # 移除标签
            content = re.sub(r"<[^>]+>", " ", content)
            # 清理空白
            content = re.sub(r"\s+", " ", content).strip()

            # 截取前 5000 字符
            if len(content) > 5000:
                content = content[:5000] + "..."

            return {
                "success": True,
                "data": {
                    "url": url,
                    "title": title,
                    "content": content,
                    "length": len(content)
                }
            }
    except Exception as e:
        return {"success": False, "error": str(e)}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "rss_subscribe": rss_subscribe_handler,
    "rss_unsubscribe": rss_unsubscribe_handler,
    "rss_list": rss_list_handler,
    "rss_fetch": rss_fetch_handler,
    "rss_check_updates": rss_check_updates_handler,
    "rss_read": rss_read_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "rss_subscribe",
        "description": "订阅 RSS 源。",
        "parameters": {
            "properties": {
                "url": {"type": "string", "description": "RSS 源 URL"},
                "name": {"type": "string", "description": "自定义名称（可选）"},
                "category": {"type": "string", "description": "分类（默认 default）"}
            },
            "required": ["url"]
        }
    },
    {
        "name": "rss_unsubscribe",
        "description": "取消订阅。",
        "parameters": {
            "properties": {
                "id": {"type": "string", "description": "订阅 ID"},
                "name": {"type": "string", "description": "订阅名称"}
            },
            "required": []
        }
    },
    {
        "name": "rss_list",
        "description": "列出所有订阅。",
        "parameters": {
            "properties": {
                "category": {"type": "string", "description": "按分类过滤"}
            },
            "required": []
        }
    },
    {
        "name": "rss_fetch",
        "description": "获取最新文章。",
        "parameters": {
            "properties": {
                "id": {"type": "string", "description": "订阅 ID"},
                "name": {"type": "string", "description": "订阅名称"},
                "url": {"type": "string", "description": "RSS 源 URL"},
                "limit": {"type": "integer", "description": "返回文章数（默认 10）"}
            },
            "required": []
        }
    },
    {
        "name": "rss_check_updates",
        "description": "检查所有订阅的更新。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "rss_read",
        "description": "读取文章内容。",
        "parameters": {
            "properties": {
                "url": {"type": "string", "description": "文章 URL"}
            },
            "required": ["url"]
        }
    },
]
