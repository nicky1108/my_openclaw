"""
core/builtin_hooks.py — 内置示例 Hook 函数
Upgrade 25 新增：提供可直接用于学习和测试的 hook 示例

包含三个示例：
  1. message_logger_hook：消息日志（注册到 MESSAGE_RECEIVED + MESSAGE_SENT）
  2. keyword_filter_hook：关键词过滤（注册到 MESSAGE_RECEIVED）
  3. session_stats_hook：会话统计（注册到 AGENT_FINISHED）

使用方式：
    from core.builtin_hooks import register_builtin_hooks
    register_builtin_hooks()  # 注册所有内置 hook

或在 server.py 的 lifespan 中调用：
    from core.builtin_hooks import register_builtin_hooks
    register_builtin_hooks()
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.hooks import hook_registry, HookEvent, HookContext

# 模块级 logger
_logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# 示例 1：消息日志 hook
# ─────────────────────────────────────────────────────────────────────────────

# 消息日志目录
_MESSAGE_LOG_DIR = Path("data/message_logs")


async def message_logger_hook(ctx: HookContext) -> None:
    """
    消息日志 hook：把所有收发消息记录到 data/message_logs/{session_id}.jsonl。

    注册到：
        - MESSAGE_RECEIVED：记录用户发送的消息
        - MESSAGE_SENT：记录 Agent 发送的回复

    日志格式：
        {"event": "message:received", "timestamp": "...", "content": "...", ...}
    """
    # 确保日志目录存在
    _MESSAGE_LOG_DIR.mkdir(parents=True, exist_ok=True)

    # 构建日志条目
    entry = {
        "event": ctx.event.value,  # 事件类型（如 "message:received"）
        "timestamp": datetime.now().isoformat(),  # ISO 格式时间戳
        "session_id": ctx.session_id,  # 会话 ID
        "content": ctx.message_content,  # 消息内容
        "channel": ctx.channel_id,  # 渠道 ID
        "user": ctx.user_id,  # 用户 ID
    }

    # 写入该 session 的日志文件（追加模式）
    log_path = _MESSAGE_LOG_DIR / f"{ctx.session_id}.jsonl"
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        _logger.debug(f"[message_logger_hook] 记录消息：{ctx.event.value}")
    except Exception as e:
        _logger.error(f"[message_logger_hook] 写入日志失败：{e}")


# ─────────────────────────────────────────────────────────────────────────────
# 示例 2：关键词过滤 hook
# ─────────────────────────────────────────────────────────────────────────────

# 屏蔽关键词列表（可从配置文件读取）
# 实际生产环境应从 config.json 或环境变量读取
_BLOCKED_KEYWORDS = [
    "屏蔽词1",  # 示例关键词，实际使用时替换
    "屏蔽词2",
    "SENSITIVE_WORD",  # 英文示例
]


async def keyword_filter_hook(ctx: HookContext) -> None:
    """
    关键词过滤 hook：命中屏蔽词时取消消息，阻止进入 Agent。

    注册到：
        - MESSAGE_RECEIVED：在消息进入处理流程前检查

    行为：
        - 检查 message_content 是否包含屏蔽关键词
        - 如果命中，设置 ctx.cancelled = True 阻止后续处理
        - 记录 warning 日志

    注意：
        - 此 hook 只对 MESSAGE_RECEIVED 事件有效
        - cancelled = True 会让 Gateway 直接返回，不调用 Agent
    """
    # 只处理 MESSAGE_RECEIVED 事件（防御性检查）
    if ctx.event != HookEvent.MESSAGE_RECEIVED:
        return

    # 获取消息内容
    content = ctx.message_content or ""
    if not content:
        return  # 空消息不检查

    # 检查是否命中屏蔽关键词
    for keyword in _BLOCKED_KEYWORDS:
        if keyword in content:
            # 命中关键词：设置 cancelled 标志，阻止后续处理
            ctx.cancelled = True
            _logger.warning(
                f"[keyword_filter_hook] 消息被过滤：keyword={keyword}，"
                f"session={ctx.session_id}，content={content[:50]}..."
            )
            return  # 找到一个就够了，直接返回


# ─────────────────────────────────────────────────────────────────────────────
# 示例 3：会话统计 hook
# ─────────────────────────────────────────────────────────────────────────────

# 会话统计字典：session_id → 完成轮次数
_session_stats: dict[str, int] = {}


async def session_stats_hook(ctx: HookContext) -> None:
    """
    会话统计 hook：统计每个 session 的 Agent 完成轮次。

    注册到：
        - AGENT_FINISHED：每次 Agent 完成一轮对话时触发

    行为：
        - 递增该 session_id 的计数器
        - 可用于监控、计费、分析等场景

    统计数据存储：
        - 模块级字典 _session_stats
        - 可通过 get_session_stats() 函数获取
    """
    # 只处理 AGENT_FINISHED 事件
    if ctx.event != HookEvent.AGENT_FINISHED:
        return

    # 递增该 session 的计数器
    session_id = ctx.session_id
    _session_stats[session_id] = _session_stats.get(session_id, 0) + 1

    _logger.info(
        f"[session_stats_hook] session={session_id}，"
        f"累计完成轮次={_session_stats[session_id]}"
    )


def get_session_stats() -> dict[str, int]:
    """
    获取所有会话的统计数据。

    返回：
        { session_id: 完成轮次数, ... }
    """
    return _session_stats.copy()


def reset_session_stats() -> None:
    """重置所有会话统计数据。"""
    global _session_stats
    _session_stats = {}
    _logger.info("[session_stats_hook] 统计数据已重置")


# ─────────────────────────────────────────────────────────────────────────────
# 注册函数
# ─────────────────────────────────────────────────────────────────────────────

def register_builtin_hooks(
    enable_message_logger: bool = True,
    enable_keyword_filter: bool = True,
    enable_session_stats: bool = True,
) -> None:
    """
    集中注册所有内置 hook，供 server.py lifespan 调用。

    参数：
        enable_message_logger: 是否启用消息日志 hook（默认 True）
        enable_keyword_filter: 是否启用关键词过滤 hook（默认 True）
        enable_session_stats: 是否启用会话统计 hook（默认 True）
    """
    if enable_message_logger:
        # 注册到 MESSAGE_RECEIVED 和 MESSAGE_SENT
        hook_registry.register(HookEvent.MESSAGE_RECEIVED, message_logger_hook)
        hook_registry.register(HookEvent.MESSAGE_SENT, message_logger_hook)
        _logger.info("[builtin_hooks] 已注册 message_logger_hook")

    if enable_keyword_filter:
        # 注册到 MESSAGE_RECEIVED
        hook_registry.register(HookEvent.MESSAGE_RECEIVED, keyword_filter_hook)
        _logger.info("[builtin_hooks] 已注册 keyword_filter_hook")

    if enable_session_stats:
        # 注册到 AGENT_FINISHED
        hook_registry.register(HookEvent.AGENT_FINISHED, session_stats_hook)
        _logger.info("[builtin_hooks] 已注册 session_stats_hook")

    _logger.info(
        f"[builtin_hooks] 注册完成：message_logger={enable_message_logger}，"
        f"keyword_filter={enable_keyword_filter}，session_stats={enable_session_stats}"
    )
