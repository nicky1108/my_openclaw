"""
core/memory_store.py — 跨会话记忆存储
职责：把记忆条目持久化到本地 JSON 文件，提供写入、搜索两个操作
设计原则：只做关键词匹配（不做向量搜索），够用就好，实现简单易懂
"""

import json   # Python 标准库：JSON 序列化和反序列化
import time   # Python 标准库：获取当前时间戳，生成唯一 ID
from pathlib import Path      # 面向对象的路径操作，比 os.path 更直观
from datetime import datetime, timezone  # 生成带时区的 ISO 格式时间字符串

# 记忆文件存储路径：放在项目根目录，以 . 开头表示「隐藏」的数据文件
# 运行时自动生成，不需要手动创建
MEMORY_FILE = Path(".openclaw-memory.json")

# 单条记忆内容的最大字符数：防止写入过长内容撑大文件
MAX_CONTENT_LENGTH = 500

# 搜索结果最多返回条数的上限：防止 LLM 一次拿到太多数据
MAX_SEARCH_RESULTS = 20


def _load_all() -> list[dict]:
    """
    从 JSON 文件读取所有记忆条目，返回 list[dict]。
    文件不存在时返回空列表（第一次运行时的正常情况）。
    JSON 解析失败时也返回空列表（防止文件损坏导致程序崩溃）。
    """
    if not MEMORY_FILE.exists():
        return []  # 文件还不存在，返回空列表，调用方正常处理即可
    try:
        # read_text 读取文件全文，json.loads 解析为 Python 对象（list）
        return json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # json.JSONDecodeError：文件内容不是合法 JSON（如文件损坏）
        # OSError：文件读取失败（如权限问题）
        # 两种情况都返回空列表，而不是让程序崩溃
        return []


def _save_all(items: list[dict]) -> None:
    """
    把所有记忆条目序列化为 JSON，写入文件。
    ensure_ascii=False：允许中文直接存储，不转成 \\uXXXX 转义序列
    indent=2：格式化输出，方便人工查看文件内容
    """
    MEMORY_FILE.write_text(
        json.dumps(items, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


def memory_write(content: str, category: str = "general") -> dict:
    """
    写入一条新记忆，返回写入结果 dict。

    参数：
        content:  要记录的内容（字符串）
        category: 分类标签，默认 "general"
                  推荐值：user_preference / project_info / decision / general

    返回：
        {"id": "mem_xxx", "saved": True}  ← 成功
        {"saved": False, "reason": "..."}  ← 失败（内容过长等）
    """
    # 内容长度检查：超长内容存储意义不大，且会快速撑大文件
    if len(content) > MAX_CONTENT_LENGTH:
        return {
            "saved": False,
            "reason": f"内容超过 {MAX_CONTENT_LENGTH} 字符限制（当前 {len(content)} 字符），请精简后重试"
        }

    # 读取现有记忆列表
    items = _load_all()

    # 构造新条目
    new_item = {
        # ID 格式：mem_ + 毫秒时间戳，保证唯一性（同一毫秒内不会写两条记忆）
        "id": f"mem_{int(time.time() * 1000)}",
        "content": content.strip(),  # strip() 去掉首尾空白，保持内容整洁
        "category": category.strip() or "general",  # 空分类默认为 general
        # timezone.utc 保证时间戳带时区信息，避免本地时间歧义
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    items.append(new_item)   # 追加到列表末尾
    _save_all(items)          # 持久化到文件

    # 只返回必要字段，不把整个条目返回给 LLM（节省 token）
    return {"id": new_item["id"], "saved": True}


def memory_search(query: str, limit: int = 5) -> dict:
    """
    在所有记忆中做关键词匹配搜索，返回匹配结果。

    参数：
        query: 搜索关键词（在 content 字段里做 in 匹配，大小写不敏感）
        limit: 最多返回几条结果，默认 5，最大 MAX_SEARCH_RESULTS

    返回：
        {"query": ..., "results": [...], "total": N}
    """
    # 防御性处理：limit 转 int，限制在合法范围内，避免 LLM 传入异常值
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 5  # 解析失败时使用默认值

    # 限制 limit 上限，防止一次返回过多内容
    limit = min(max(1, limit), MAX_SEARCH_RESULTS)

    items = _load_all()                # 读取所有记忆
    query_lower = query.lower()        # 统一转小写，实现大小写不敏感匹配

    # 列表推导式：遍历所有条目，保留 content 中包含 query 的条目
    # 注意：只截取前 limit 条，不做排序（按写入顺序）
    matched = [
        item for item in items
        if query_lower in item["content"].lower()  # 关键词包含匹配
    ][:limit]  # 切片取前 limit 条

    return {
        "query": query,           # 回显搜索词，方便 LLM 确认
        "results": matched,       # 匹配到的条目列表
        "total": len(matched),    # 本次返回的条目数
    }


def memory_load_recent(limit: int = 10) -> list[dict]:
    """
    读取最近写入的 N 条记忆，用于在 System Prompt 中注入上下文。

    参数：
        limit: 最多取几条，默认 10

    返回：
        最近 limit 条记忆的 list（按写入顺序，最新的在最后）
    """
    items = _load_all()
    # 取列表末尾 limit 条（最新的记忆），比翻转整个列表更高效
    return items[-limit:] if len(items) > limit else items
