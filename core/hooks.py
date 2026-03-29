"""
core/hooks.py — Hooks 事件体系
Upgrade 25：完善 Hooks 事件体系，补充消息层、会话层、Agent 层、命令层事件

提供：
  - HookEvent 枚举：定义所有 hook 事件类型（共 11 个）
  - HookContext dataclass：传递给 hook 函数的上下文对象
  - HookRegistry 单例：管理所有 hook 注册和触发

设计说明：
  - Upgrade 19 已实现 pre_tool / post_tool 两个工具层事件
  - 本次补充 9 个新事件，覆盖消息层、会话层、Agent 层、命令层
  - hook 函数可修改 ctx 中的字段（如 message_content），影响后续处理
  - hook 函数可设置 ctx.cancelled = True 拦截/取消后续操作
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional

# 模块级 logger
_logger = logging.getLogger(__name__)


class HookEvent(str, Enum):
    """
    Hooks 事件枚举（完整版，共 11 个事件）。

    分层设计：
      - 工具层（Upgrade 19 已有）：PRE_TOOL / POST_TOOL
      - 消息层（本次新增）：MESSAGE_RECEIVED / MESSAGE_PREPROCESSED / MESSAGE_SENT
      - 会话层（本次新增）：SESSION_CREATED / SESSION_ENDED
      - Agent 层（本次新增）：AGENT_STARTED / AGENT_FINISHED / AGENT_ERROR
      - 命令层（本次新增）：COMMAND_SLASH
    """

    # ── 工具层（Upgrade 19 已有）──
    PRE_TOOL = "pre_tool"          # 工具执行前
    POST_TOOL = "post_tool"        # 工具执行后

    # ── 消息层（本次新增）──
    MESSAGE_RECEIVED = "message:received"         # 消息被 Gateway 收到（最早触发点）
    MESSAGE_PREPROCESSED = "message:preprocessed" # 消息预处理后、进入 Agent 前
    MESSAGE_SENT = "message:sent"                 # Agent 回复发出后

    # ── 会话层（本次新增）──
    SESSION_CREATED = "session:created"           # 新会话创建时
    SESSION_ENDED = "session:ended"               # 会话结束/超时时

    # ── Agent 层（本次新增）──
    AGENT_STARTED = "agent:started"              # 一轮对话开始
    AGENT_FINISHED = "agent:finished"            # 一轮对话正常结束
    AGENT_ERROR = "agent:error"                  # 一轮对话出错

    # ── 命令层（本次新增）──
    COMMAND_SLASH = "command:slash"              # 用户发 /xxx 斜杠命令


@dataclass
class HookContext:
    """
    传递给 hook 函数的上下文对象（完整版）。

    设计原则：
      - 所有字段均为 Optional，不同事件只填充相关字段
      - hook 函数可读取任意字段
      - 部分 mutable 字段（如 message_content）可被 hook 修改，影响后续处理
      - cancelled 字段设为 True 可取消后续操作
      - extra 字段为 hook 函数提供自由读写空间
    """
    event: HookEvent  # 触发此上下文的事件类型
    session_id: str   # 当前会话 ID

    # ── 工具相关（PRE_TOOL / POST_TOOL，Upgrade 19 已有）──
    tool_name: Optional[str] = None      # 工具名称
    tool_args: Optional[dict] = None     # 工具参数
    tool_result: Optional[Any] = None    # 工具执行结果（POST_TOOL 时有值）
    tool_error: Optional[Exception] = None  # 工具执行异常（出错时有值）

    # ── 消息相关（MESSAGE_* 事件）──
    message_content: Optional[str] = None   # hook 可修改此字段影响后续处理
    message_id: Optional[str] = None        # 消息唯一 ID
    channel_id: Optional[str] = None        # 渠道 ID（如 dingtalk、terminal）
    user_id: Optional[str] = None           # 用户 ID

    # ── 会话相关（SESSION_* 事件）──
    session_metadata: Optional[dict] = None  # 会话元数据（含 created_at/ended_at 等）

    # ── Agent 相关（AGENT_* 事件）──
    turn_index: Optional[int] = None          # 当前是第几轮对话
    agent_error: Optional[Exception] = None   # AGENT_ERROR 时有值

    # ── 命令相关（COMMAND_SLASH 事件）──
    command_name: Optional[str] = None        # 如 "reset"、"new"
    command_args: Optional[str] = None        # 命令参数字符串

    # ── 通用扩展 ──
    extra: dict = field(default_factory=dict)  # hook 函数可自由读写
    cancelled: bool = False                     # True 时取消后续操作


# HookHandler 类型别名：hook 函数签名
HookHandler = Callable[[HookContext], None]


class HookRegistry:
    """
    Hook 注册表：管理所有 hook 的注册和触发。

    使用方式：
        from core.hooks import hook_registry, HookEvent, HookContext

        # 注册 hook
        @hook_registry.on(HookEvent.MESSAGE_RECEIVED)
        async def my_hook(ctx: HookContext) -> None:
            print(f"收到消息: {ctx.message_content}")

        # 或直接注册函数
        hook_registry.register(HookEvent.MESSAGE_RECEIVED, my_hook)

        # 触发 hook（内部使用）
        ctx = HookContext(event=HookEvent.MESSAGE_RECEIVED, session_id="xxx", ...)
        ctx = await hook_registry.emit(HookEvent.MESSAGE_RECEIVED, ctx)
    """

    def __init__(self):
        """初始化注册表，为所有事件类型预分配空列表。"""
        # _handlers: { HookEvent -> list[HookHandler] }
        # 用所有 HookEvent 成员初始化，确保新增事件也有空列表
        self._handlers: dict[HookEvent, list[HookHandler]] = {
            event: [] for event in HookEvent
        }

    def register(self, event: HookEvent, handler: HookHandler) -> None:
        """
        注册一个 hook 处理函数到指定事件。

        参数：
            event: 要监听的事件类型
            handler: hook 处理函数，签名 fn(ctx: HookContext) -> None
                     可以是同步函数或 async 函数
        """
        if event not in self._handlers:
            self._handlers[event] = []  # 防御性：确保 key 存在
        self._handlers[event].append(handler)
        _logger.debug(f"[HookRegistry] 注册 hook: {event.value} -> {handler.__name__}")

    def on(self, event: HookEvent) -> Callable:
        """
        装饰器方式注册 hook。

        使用示例：
            @hook_registry.on(HookEvent.MESSAGE_RECEIVED)
            async def my_hook(ctx: HookContext) -> None:
                ...
        """
        def decorator(func: HookHandler) -> HookHandler:
            self.register(event, func)
            return func
        return decorator

    async def emit(self, event: HookEvent, ctx: HookContext) -> HookContext:
        """
        触发指定事件的所有 hook 处理函数。

        重要特性：
          1. 每个 handler 都包在 try/except 里，异常不影响其他 handler
          2. handler 可以是同步函数或 async 函数
          3. 返回传入的 ctx（可能被 handler 修改）

        参数：
            event: 要触发的事件类型
            ctx: 传递给 handler 的上下文对象

        返回：
            同一个 ctx 对象（可能被 handler 修改）
        """
        handlers = self._handlers.get(event, [])
        if not handlers:
            return ctx  # 没有注册的 handler，直接返回

        _logger.debug(f"[HookRegistry] 触发 {event.value}，共 {len(handlers)} 个 handler")

        for handler in handlers:
            try:
                # 兼容同步和异步 handler
                import asyncio
                import inspect
                if inspect.iscoroutinefunction(handler):
                    await handler(ctx)  # 异步函数：await
                else:
                    handler(ctx)  # 同步函数：直接调用
            except Exception as e:
                # hook 内部异常不影响主流程，只记录日志
                _logger.error(
                    f"[HookRegistry] hook {handler.__name__} 执行异常: {e}",
                    exc_info=True
                )

        return ctx

    def list_handlers(self) -> dict[str, list[str]]:
        """
        列出当前所有已注册的 hook 处理函数（调试用）。

        返回：
            { "event_name": ["handler1_name", "handler2_name", ...], ... }
        """
        result = {}
        for event, handlers in self._handlers.items():
            if handlers:  # 只返回有 handler 的事件
                result[event.value] = [h.__name__ for h in handlers]
        return result

    def clear(self, event: Optional[HookEvent] = None) -> None:
        """
        清除指定事件的所有 handler，或清除所有 handler。

        参数：
            event: 指定要清除的事件；为 None 时清除所有
        """
        if event is None:
            # 清除所有
            for evt in self._handlers:
                self._handlers[evt] = []
            _logger.info("[HookRegistry] 已清除所有 hook")
        else:
            # 清除指定事件
            self._handlers[event] = []
            _logger.info(f"[HookRegistry] 已清除 {event.value} 的所有 hook")


# 全局单例：所有模块共享同一个 HookRegistry 实例
hook_registry = HookRegistry()
