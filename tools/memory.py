"""
tools/memory.py — 记忆工具（memory_write / memory_search）
职责：把 core.memory_store 的函数包装成 ToolRegistry 可注册的 handler 格式
handler 签名统一为：handler(args: dict, base_dir: str) -> str
"""

import json  # 用于把返回结果 dict 序列化为 JSON 字符串，方便 LLM 读取

# 从核心模块引入实际的存储逻辑
from core.memory_store import memory_write, memory_search


def memory_write_handler(args: dict, base_dir: str) -> str:
    """
    memory_write 工具的 handler。
    把用户希望记住的信息写入本地记忆文件。

    LLM 传入的 args 示例：
        {"content": "用户喜欢 Python", "category": "user_preference"}
        {"content": "项目名是 my_openclaw"}   ← category 可省略
    """
    # 从 args 中取 content，strip() 去掉首尾空白
    content = args.get("content", "").strip()

    # content 是必填字段，缺失时直接返回错误提示
    if not content:
        return "错误：memory_write 需要 content 参数（要记录的内容）"

    # category 是可选字段，缺失时 memory_write 内部默认用 "general"
    category = args.get("category", "general")

    # 调用核心模块写入记忆，拿到结果 dict
    result = memory_write(content=content, category=category)

    # 把 dict 序列化为格式化 JSON 字符串返回给 LLM
    # ensure_ascii=False：中文直接显示，不转转义序列
    return json.dumps(result, ensure_ascii=False, indent=2)


def memory_search_handler(args: dict, base_dir: str) -> str:
    """
    memory_search 工具的 handler。
    在已存储的记忆中搜索关键词，返回匹配结果。

    LLM 传入的 args 示例：
        {"query": "Python"}
        {"query": "项目", "limit": 3}
    """
    # query 是必填字段
    query = args.get("query", "").strip()
    if not query:
        return "错误：memory_search 需要 query 参数（搜索关键词）"

    # limit 是可选字段，默认 5
    limit = args.get("limit", 5)

    # 调用核心模块执行搜索
    result = memory_search(query=query, limit=limit)

    # 序列化为 JSON 字符串返回
    return json.dumps(result, ensure_ascii=False, indent=2)
