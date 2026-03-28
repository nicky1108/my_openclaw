"""
tools/send_card.py — 钉钉 ActionCard 交互卡片发送工具（Upgrade 16）

功能：让 LLM 主动发送带按钮的交互卡片给用户（而不仅仅是被动回复）。

适用场景：
  - 任务完成后给用户多个操作选项：「查看详情 / 重新生成 / 忽略」
  - 审批场景：「允许执行 / 取消」
  - 多步引导：「继续 / 跳过 / 查看帮助」

注意：此工具仅对钉钉渠道有效。在其他渠道（terminal、浏览器）调用时会返回不支持提示。
"""

import logging                    # 日志模块，用于记录工具执行状态
from typing import Any            # Any 类型注解，用于 context 参数类型

logger = logging.getLogger(__name__)  # 获取当前模块的 logger 实例


# ── 工具 Schema 定义（供 tool_registry 注册用）─────────────────────────────────

SEND_CARD_SCHEMA = {
    "name": "send_card",  # 工具名称，LLM 调用时使用此名称
    "description": (
        "向钉钉用户发送带按钮的 ActionCard 交互卡片。"  # 工具用途描述
        "使用场景：任务完成后提供操作选项、审批确认、多步引导。"  # 适用场景说明
        "仅限钉钉渠道有效，其他渠道请用普通回复。"  # 渠道限制说明
        "按钮数量建议 2~4 个，过多会影响显示效果。"  # 使用建议
        "用户点击按钮后，按钮文字会作为新消息发回来，Agent 正常处理即可。"  # 交互机制说明
    ),
    "parameters": {
        "type": "object",  # JSON Schema 固定类型
        "properties": {
            "user_id": {
                "type": "string",  # 参数类型：字符串
                "description": "接收卡片的钉钉用户 ID（从当前会话上下文中获取）",  # 参数说明
            },
            "title": {
                "type": "string",  # 参数类型：字符串
                "description": "卡片标题，简洁明了，最多 20 个字",  # 参数说明
            },
            "content": {
                "type": "string",  # 参数类型：字符串
                "description": "卡片正文，支持 Markdown 格式，描述操作背景或结果",  # 参数说明
            },
            "buttons": {
                "type": "array",  # 参数类型：数组
                "items": {"type": "string"},  # 数组元素类型：字符串
                "description": "按钮文字列表，建议 2~4 个，如 [\"查看详情\", \"重新生成\", \"忽略\"]",  # 参数说明
                "minItems": 1,  # 最少 1 个按钮
                "maxItems": 4,  # 最多 4 个按钮
            },
        },
        "required": ["user_id", "title", "content", "buttons"],  # 必填参数列表
    },
}


# ── 工具函数实现 ───────────────────────────────────────────────────────────────

async def send_card(
    args: dict,                       # 由 tool_registry 传入的参数字典，包含 user_id/title/content/buttons
    base_dir: str,                    # 工具注册时指定的 base_dir（send_card 不使用，保持接口统一）
    context: dict[str, Any] = None,   # 由 tool_registry 注入，包含 channel_adapter、channel_id 等
) -> str:
    """
    发送钉钉 ActionCard 交互卡片。

    args 字典包含 LLM 传入的参数：
      - user_id: 接收卡片的用户 ID
      - title: 卡片标题
      - content: 卡片正文
      - buttons: 按钮文字列表

    context 字典由框架注入，包含：
      - channel_adapter: 当前渠道的 Adapter 实例（用于调用 send()）
      - channel_id: 当前渠道标识符（用于判断是否是钉钉渠道）
      - session_key: 当前会话 key（用于日志追踪）

    返回值：给 LLM 看的执行结果描述字符串。
    """
    # 从 args 字典中提取参数（LLM 调用时传入）
    user_id = args.get("user_id", "")       # 接收卡片的用户 ID
    title = args.get("title", "")           # 卡片标题
    content = args.get("content", "")       # 卡片正文
    buttons = args.get("buttons", [])       # 按钮文字列表

    # 从 context 里拿到渠道 Adapter（context 由工具执行框架注入）
    channel_adapter = context.get("channel_adapter") if context else None
    channel_id = context.get("channel_id", "unknown") if context else "unknown"

    # 检查是否在钉钉渠道（send_card 只对钉钉有效）
    if channel_id != "dingtalk" or channel_adapter is None:
        logger.warning(
            f"[send_card] 当前渠道 {channel_id!r} 不支持 send_card，工具调用被忽略"
        )
        # 返回友好提示，让 LLM 知道这次调用没生效（不抛异常，避免 LLM 报错循环）
        return f"[send_card] 当前渠道（{channel_id}）不支持交互卡片，请用普通文字回复。"

    # 构建 OutgoingMessage（card 类型）
    from channels.types import OutgoingMessage  # 导入出站消息类型（延迟导入避免循环依赖）

    # 构建按钮列表：每项包含 title 和 value（value 和 title 相同：点击后发回按钮文字）
    card_actions = [
        {"title": btn, "value": btn}   # value 和 title 相同，点击后原样发回
        for btn in buttons
    ]

    # 构建出站消息对象
    out_msg = OutgoingMessage(
        channel_id=channel_id,  # 目标渠道
        user_id=user_id,        # 目标用户
        text=f"**{title}**\n\n{content}",    # 正文 = 标题加粗 + 换行 + 内容
        message_type="card",                  # 指定卡片类型，触发 DingTalkAdapter 的 ActionCard 路径
        card_actions=card_actions,            # 按钮列表
    )

    try:
        await channel_adapter.send(out_msg)   # 调用 DingTalkAdapter.send() 发出卡片
        logger.info(
            f"[send_card] 卡片已发送 → user_id={user_id}，"
            f"按钮：{buttons}，渠道：{channel_id}"
        )
        # 返回成功消息给 LLM
        return f"卡片已发送给用户 {user_id}，包含 {len(buttons)} 个按钮：{', '.join(buttons)}"
    except Exception as e:
        # 捕获异常，记录日志并返回错误消息
        logger.error(f"[send_card] 发送失败：{e}", exc_info=True)
        return f"卡片发送失败：{e}"


# ── 注册入口（供 tool_registry 调用）────────────────────────────────────────────

# 工具注册字典，key = 工具名，value = 异步函数
SKILL_HANDLERS = {
    "send_card": send_card,  # 注册 send_card 工具
}

# 工具 Schema 列表，供 LLM 的 tools 参数使用
SKILL_TOOL_SCHEMAS = [SEND_CARD_SCHEMA]  # 包含工具定义的 Schema
