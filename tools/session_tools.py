"""
session_tools.py — session 工具三件套

提供三个工具让 Agent 可以自诊断会话状态：
  session_status   — 当前 session 的基本信息
  sessions_list    — 所有活跃 session 列表
  sessions_history — 指定 session 的消息历史（自动 redact 敏感信息）

参考 openclaw src/tools/session-status.ts / sessions-list.ts / sessions-history.ts
"""

import re
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# 用于检测敏感信息的正则模式列表
_REDACT_PATTERNS = [
    re.compile(r'sk-[a-zA-Z0-9]{20,}'),           # OpenAI / Anthropic API Key
    re.compile(r'Bearer\s+[a-zA-Z0-9\-._~+/]+=*'), # Bearer Token
    re.compile(r'[a-zA-Z0-9]{32,}'),               # 通用长 token（32字符以上纯字母数字串）
]


def _redact_sensitive(text: str) -> str:
    """
    对文本中的敏感信息进行 redact（替换为 [REDACTED]）。
    保护 API Key、Bearer Token 等不被泄露到 LLM 上下文。
    """
    result = text
    for pattern in _REDACT_PATTERNS:
        # 将匹配到的敏感字符串替换为 [REDACTED]
        result = pattern.sub("[REDACTED]", result)
    return result


# ── session_status 工具 ──────────────────────────────────────────────────────

SESSION_STATUS_SCHEMA = {
    "name": "session_status",                      # 工具名，LLM 通过此名称调用
    "description": (
        "查询当前或指定会话的状态信息，包括消息数量、话题标题、创建时间等。"
    ),
    "parameters": {
        "type": "object",                          # 参数类型为 JSON 对象
        "properties": {
            "session_id": {
                "type": "string",                  # 字符串类型
                "description": "要查询的会话 ID（不填则查询当前会话）",
            }
        },
    },
}


async def session_status(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（包含 session_manager 和 session_id）
) -> str:
    """
    查询当前 session 的基本信息。
    返回 JSON 格式的状态摘要。
    """
    # 从 context 里获取 session_manager（由 gateway.py 注入）
    session_manager = context.get("session_manager") if context else None
    if not session_manager:
        return json.dumps({"error": "session_manager 未注入"}, ensure_ascii=False)

    # 获取指定 session，优先使用参数中的 session_id，否则使用当前 session_id
    target_id = args.get("session_id") or (context.get("session_id") if context else "")
    if not target_id:
        return json.dumps({"error": "session_id 不能为空"}, ensure_ascii=False)

    # 获取 session 实例
    session = session_manager.get_session(target_id)
    if not session:
        return json.dumps({"error": f"未找到 session: {target_id}"}, ensure_ascii=False)

    # 统计消息数量
    messages = getattr(session, "messages", [])
    message_count = len(messages)

    # 统计用户消息数量（role=user 的消息）
    user_msg_count = sum(1 for m in messages if m.get("role") == "user")

    # 构造状态摘要
    status = {
        "session_id": target_id,
        "message_count": message_count,                           # 历史消息条数
        "user_message_count": user_msg_count,                     # 用户消息条数
        "topic": getattr(session, "topic", None),                 # 话题标题
        "created_at": getattr(session, "created_at", None),       # 创建时间戳
        "last_active_at": getattr(session, "last_active_at", None),  # 最后活跃时间戳
        "fast_mode": getattr(session, "fast_mode", None),         # Fast Mode 状态
    }
    return json.dumps(status, ensure_ascii=False, indent=2)


# ── sessions_list 工具 ────────────────────────────────────────────────────────

SESSIONS_LIST_SCHEMA = {
    "name": "sessions_list",                       # 工具名，LLM 通过此名称调用
    "description": "列出所有活跃的会话，按最近活动时间倒序排列。",
    "parameters": {
        "type": "object",                          # 无参数
        "properties": {},
    },
}


async def sessions_list(
    args: dict,                        # 工具参数字典（此工具不需要参数）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（包含 session_manager）
) -> str:
    """
    列出所有活跃 session。
    按最后活动时间倒序排列（最近的在前）。
    """
    # 从 context 里获取 session_manager（由 gateway.py 注入）
    session_manager = context.get("session_manager") if context else None
    if not session_manager:
        return json.dumps({"error": "session_manager 未注入"}, ensure_ascii=False)

    # 获取所有 session 的摘要列表
    all_sessions = session_manager.list_sessions()  # 返回所有 Session 摘要列表

    if not all_sessions:
        return json.dumps({"sessions": [], "total": 0}, ensure_ascii=False)

    # 整理每个 session 的摘要信息
    session_summaries = []
    for s in all_sessions:
        session_summaries.append({
            "session_id": s.get("session_id", ""),
            "message_count": s.get("message_count", 0),
            "topic": s.get("topic"),  # 话题标题可能为 None
            "last_active_at": s.get("last_active_at"),  # 最后活跃时间戳
        })

    # 按 last_active_at 倒序排列（最近活跃的排前面）
    session_summaries.sort(
        key=lambda x: x.get("last_active_at") or 0,  # None 值放最后
        reverse=True,
    )

    result = {
        "sessions": session_summaries,
        "total": len(session_summaries),
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── sessions_history 工具 ──────────────────────────────────────────────────────

SESSIONS_HISTORY_SCHEMA = {
    "name": "sessions_history",                    # 工具名，LLM 通过此名称调用
    "description": (
        "查询指定会话的消息历史。敏感信息自动脱敏，超长内容自动截断。"
    ),
    "parameters": {
        "type": "object",                          # 参数类型为 JSON 对象
        "properties": {
            "session_id": {
                "type": "string",                  # 字符串类型
                "description": "要查询的会话 ID",
            },
            "limit": {
                "type": "integer",                 # 整数类型
                "description": "返回最近 N 条消息（默认 50）",
            },
        },
        "required": ["session_id"],               # session_id 为必填参数
    },
}


async def sessions_history(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（包含 session_manager）
) -> str:
    """
    查询指定 session 的完整消息历史。
    自动 redact 敏感信息，超长消息截断到前 500 字符。
    """
    # 从 context 里获取 session_manager（由 gateway.py 注入）
    session_manager = context.get("session_manager") if context else None
    if not session_manager:
        return json.dumps({"error": "session_manager 未注入"}, ensure_ascii=False)

    # 获取要查询的 session_id
    target_id = args.get("session_id")
    if not target_id:
        return json.dumps({"error": "session_id 不能为空"}, ensure_ascii=False)

    # 获取 session 实例
    session = session_manager.get_session(target_id)
    if not session:
        return json.dumps({"error": f"未找到 session: {target_id}"}, ensure_ascii=False)

    messages = getattr(session, "messages", [])
    # 可选：限制返回的消息数（避免上下文过长）
    limit = int(args.get("limit", 50))
    messages = messages[-limit:]  # 取最后 N 条

    sanitized = []
    for msg in messages:
        role = msg.get("role", "unknown")
        content = msg.get("content", "")

        # 处理 content 为字符串的情况
        if isinstance(content, str):
            # 截断超长消息
            if len(content) > 500:
                content = content[:500] + "...[截断]"
            # 敏感信息 redact
            content = _redact_sensitive(content)
            sanitized.append({"role": role, "content": content})
        elif isinstance(content, list):
            # content 为列表（tool_use / tool_result 等结构）时，转为字符串摘要
            content_str = json.dumps(content, ensure_ascii=False)[:500]
            content_str = _redact_sensitive(content_str)
            sanitized.append({"role": role, "content": content_str + "...[结构化内容]"})
        elif content is None:
            # content 为 None 时（如仅有 tool_calls 的 assistant 消息），跳过或显示占位
            sanitized.append({"role": role, "content": "[无文本内容]"})
        else:
            # 其他类型转字符串处理
            content_str = str(content)[:500]
            content_str = _redact_sensitive(content_str)
            sanitized.append({"role": role, "content": content_str})

    result = {
        "session_id": target_id,
        "message_count": len(sanitized),
        "messages": sanitized,
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 注册入口 ──────────────────────────────────────────────────────────────────

# Handler 映射（工具名 → 处理函数）
SKILL_HANDLERS = {
    "session_status": session_status,
    "sessions_list": sessions_list,
    "sessions_history": sessions_history,
}

# Tool Schemas 列表（供 PromptBuilder 生成 function calling 定义）
SKILL_TOOL_SCHEMAS = [
    SESSION_STATUS_SCHEMA,
    SESSIONS_LIST_SCHEMA,
    SESSIONS_HISTORY_SCHEMA,
]
