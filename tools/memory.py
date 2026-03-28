"""
tools/memory.py — 记忆工具（memory_write / memory_search）

Upgrade04 修改：
- memory_search 的返回值新增了 "created"（写入日期）字段
- 工具的 input schema 和 handler 签名保持不变，对 Agent 和用户完全透明
- 内部调用 core/memory_store.py 的接口不变（两个函数名称和参数均未变）
"""

from core.memory_store import memory_write, memory_search  # 存储层函数


# ── 工具 Schema（告诉 LLM 工具怎么用）─────────────────────────────────

MEMORY_WRITE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "memory_write",
        "description": (
            "把一条重要信息写入长期记忆。"
            "适用于用户告知的个人信息、偏好、重要事实、任务进展等值得跨会话记住的内容。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "记忆分类，只用以下几种：user_info（用户信息）、preference（偏好）、fact（事实）、task（任务/进展）",
                },
                "content": {
                    "type": "string",
                    "description": "记忆内容，一句话简洁描述，不超过 100 字",
                },
            },
            "required": ["category", "content"],
        },
    },
}

MEMORY_SEARCH_SCHEMA = {
    "type": "function",
    "function": {
        "name": "memory_search",
        "description": (
            "在长期记忆中搜索与关键词相关的信息。"
            "当用户询问「我之前说过…」「你还记得…」或需要历史背景时调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "搜索关键词，尽量具体（如人名、事件名、偏好描述）",
                },
            },
            "required": ["keyword"],
        },
    },
}


# ── 工具 Handler（实际执行逻辑）─────────────────────────────────────────

async def handle_memory_write(args: dict) -> str:
    """
    memory_write 工具执行函数（Upgrade01 已改为 async def）。

    参数：
        args: LLM 传来的参数字典，包含 category 和 content

    返回：
        执行结果字符串，直接作为工具结果返回给 LLM
    """
    category = args.get("category", "fact")           # 从 LLM 参数中取分类
    content  = args.get("content", "").strip()        # 从 LLM 参数中取内容，去首尾空白

    if not content:
        return "错误：content 不能为空"  # 空内容不写入，返回错误提示给 LLM

    success = memory_write(category, content)  # 调用存储层写入记忆

    if success:
        return f"记忆已写入：[{category}] {content}"  # 成功提示，让 LLM 知道写入完成
    else:
        return "记忆写入失败，请稍后重试"


async def handle_memory_search(args: dict) -> str:
    """
    memory_search 工具执行函数（Upgrade01 已改为 async def）。

    参数：
        args: LLM 传来的参数字典，包含 keyword

    返回：
        执行结果字符串，包含所有匹配记忆的格式化列表
        无结果时返回「未找到相关记忆」提示，让 LLM 知道没有历史背景
    """
    keyword = args.get("keyword", "").strip()  # 从 LLM 参数中取关键词

    if not keyword:
        return "错误：keyword 不能为空"

    results = memory_search(keyword, top_k=5)  # 调用存储层，最多返回 5 条

    if not results:
        return f"未找到与「{keyword}」相关的记忆。"  # 明确告知 LLM 没有历史记录

    # 格式化返回：每条记忆一行，格式 [分类] 内容（附写入日期）
    lines = [
        f"- [{item['category']}] {item['content']}"
        + (f"（{item['created']}）" if item.get("created") else "")
        for item in results
    ]
    return "找到以下相关记忆：\n" + "\n".join(lines)


# ── 工具注册信息（供 ToolRegistry 使用）────────────────────────────────

SKILL_TOOL_SCHEMAS = [MEMORY_WRITE_SCHEMA, MEMORY_SEARCH_SCHEMA]

SKILL_HANDLERS = {
    "memory_write":  handle_memory_write,
    "memory_search": handle_memory_search,
}
