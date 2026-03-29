"""
message_tools.py — message 主动发消息工具

支持四种操作：
  send      — 向指定 peer 发送新消息
  reply     — 回复一条特定消息（带 message_id）
  broadcast — 向多个 peer 广播消息
  reaction  — 对消息添加 emoji 反应

参考 openclaw src/tools/message.ts
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def message_tool(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（包含 session_manager 等）
) -> str:
    """
    message 工具主入口，根据 action 参数分发到具体操作。
    所有操作通过 Gateway 发送，走统一出口（包含 NO_REPLY 过滤）。
    """
    # 从 context 里获取 session_manager（由 gateway.py 注入）
    session_manager = context.get("session_manager") if context else None
    if not session_manager:
        return "错误：session_manager 未注入"

    # 获取 Gateway 实例（通过 session_manager 找到关联的 gateway）
    # 由于 Gateway 没有单例模式，我们需要从 server.py 获取全局 gateway 实例
    from server import gateway  # 延迟导入，避免循环依赖
    if not gateway:
        return "错误：Gateway 未初始化"

    action = args.get("action", "send")  # 获取操作类型，默认 send

    # 根据 action 分发到不同的处理函数
    if action == "send":
        return await _send(gateway, args)
    elif action == "reply":
        return await _reply(gateway, args)
    elif action == "broadcast":
        return await _broadcast(gateway, args)
    elif action == "reaction":
        return await _reaction(gateway, args)
    else:
        # 未知 action，返回友好错误
        return f"错误：未知 action={action}，支持 send / reply / broadcast / reaction"


async def _send(gateway, args: dict) -> str:
    """向指定 peer 发送新消息"""
    provider = args.get("provider", "")  # 渠道标识符（如 telegram、dingtalk）
    peer_id  = args.get("peer_id", "")   # 接收方 ID
    text     = args.get("text", "")      # 消息内容

    # 校验必填参数
    if not all([provider, peer_id, text]):
        # 必填字段缺失，返回明确错误
        return "错误：send 需要 provider / peer_id / text 三个参数"

    # 调用 Gateway 的 send_to_peer 方法发送消息
    return await gateway.send_to_peer(
        provider=provider,
        peer_id=peer_id,
        text=text,
    )


async def _reply(gateway, args: dict) -> str:
    """回复一条特定消息（带 message_id，渠道会显示为引用回复）"""
    provider   = args.get("provider", "")     # 渠道标识符
    peer_id    = args.get("peer_id", "")      # 接收方 ID
    message_id = args.get("message_id", "")   # 被回复的消息 ID
    text       = args.get("text", "")         # 回复内容

    # 校验必填参数（message_id 可选，有些渠道支持无引用回复）
    if not all([provider, peer_id, text]):
        return "错误：reply 需要 provider / peer_id / text 参数"

    # reply 和 send 的区别在于附带 reply_to_id（渠道适配器处理引用展示）
    return await gateway.send_to_peer(
        provider=provider,
        peer_id=peer_id,
        text=text,
        reply_to_id=message_id,  # 引用回复的消息 ID
    )


async def _broadcast(gateway, args: dict) -> str:
    """向多个 peer 广播同一条消息"""
    targets = args.get("targets", [])  # 格式：[{"provider": "...", "peer_id": "..."}, ...]
    text    = args.get("text", "")     # 广播内容

    # 校验必填参数
    if not targets or not text:
        return "错误：broadcast 需要 targets（列表）和 text 参数"

    results = []
    for target in targets:
        provider = target.get("provider", "")
        peer_id  = target.get("peer_id", "")
        if provider and peer_id:
            # 逐个发送，捕获单条失败不中断整体广播
            try:
                result = await gateway.send_to_peer(
                    provider=provider,
                    peer_id=peer_id,
                    text=text,
                )
                results.append(f"✅ {provider}/{peer_id}: {result}")
            except Exception as e:
                # 单条发送失败，记录错误但继续发送其他目标
                results.append(f"❌ {provider}/{peer_id}: 发送失败 - {e}")
        else:
            # 跳过无效的目标配置
            results.append(f"⚠️ 跳过无效目标: {target}")

    # 返回所有发送结果的汇总
    return "\n".join(results) if results else "没有有效的发送目标"


async def _reaction(gateway, args: dict) -> str:
    """对消息添加 emoji 反应"""
    provider   = args.get("provider", "")     # 渠道标识符
    peer_id    = args.get("peer_id", "")      # 消息所在会话 ID
    message_id = args.get("message_id", "")   # 被反应的消息 ID
    emoji      = args.get("emoji", "👍")      # emoji 表情，默认点赞

    # 校验必填参数
    if not all([provider, peer_id, message_id]):
        return "错误：reaction 需要 provider / peer_id / message_id 参数"

    # 调用 Gateway 的 send_reaction 方法
    return await gateway.send_reaction(
        provider=provider,
        peer_id=peer_id,
        message_id=message_id,
        emoji=emoji,
    )


# ── 注册入口 ──────────────────────────────────────────────────────────────────

# Tool Schema（注册给 LLM 使用）
SKILL_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "message",
            "description": (
                "主动向渠道用户发送消息。支持四种操作：\n"
                "- send: 向指定用户发新消息\n"
                "- reply: 回复特定消息（带引用）\n"
                "- broadcast: 向多个用户广播同一条消息\n"
                "- reaction: 对消息添加 emoji 反应"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["send", "reply", "broadcast", "reaction"],
                        "description": "操作类型",
                    },
                    "provider": {
                        "type": "string",
                        "description": "渠道名（如 telegram / dingtalk / cli）",
                    },
                    "peer_id": {
                        "type": "string",
                        "description": "接收方 ID（用户 ID 或群组 ID）",
                    },
                    "text": {
                        "type": "string",
                        "description": "消息文本内容",
                    },
                    "message_id": {
                        "type": "string",
                        "description": "被回复/被 reaction 的原始消息 ID（reply / reaction 时必填）",
                    },
                    "emoji": {
                        "type": "string",
                        "description": "reaction 的 emoji（默认 👍）",
                    },
                    "targets": {
                        "type": "array",
                        "description": "broadcast 的目标列表，每项格式 {provider, peer_id}",
                        "items": {
                            "type": "object",
                            "properties": {
                                "provider": {"type": "string"},
                                "peer_id": {"type": "string"},
                            },
                        },
                    },
                },
                "required": ["action"],
            },
        },
    },
]

# Handler 映射（工具名 → 处理函数）
SKILL_HANDLERS = {
    "message": message_tool,
}
