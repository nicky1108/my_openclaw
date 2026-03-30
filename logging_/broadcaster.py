# logging_/broadcaster.py
# 日志广播器：将新产生的日志实时推送到已连接的 WebSocket 客户端
# 原理：作为额外的 logging.Handler，挂载到 LogManager，与文件写入同时触发

import asyncio  # 用于异步广播
import json  # 用于序列化日志条目
import logging  # 继承 logging.Handler
from typing import Set  # 类型注解支持

# 全局单例广播器，供整个应用共享
log_broadcaster = None

def get_log_broadcaster() -> "LogBroadcaster":
    """获取全局广播器单例，应用启动时调用 init_broadcaster() 初始化后使用"""
    global log_broadcaster
    return log_broadcaster

def init_broadcaster() -> "LogBroadcaster":
    """初始化全局广播器，在 main.py 启动时调用一次"""
    global log_broadcaster
    log_broadcaster = LogBroadcaster()
    return log_broadcaster


class LogBroadcaster:
    """
    日志实时广播器
    管理所有已连接 /ws/logs 的 WebSocket 客户端，每条新日志触发广播
    """

    def __init__(self):
        # 当前已连接的 WebSocket 客户端集合（使用 set 避免重复）
        self._clients: Set = set()

    def add_client(self, ws):
        """注册新的 WebSocket 连接，客户端连接 /ws/logs 时调用"""
        self._clients.add(ws)

    def remove_client(self, ws):
        """移除断开的 WebSocket 连接，discard 不会在不存在时报错"""
        self._clients.discard(ws)

    async def broadcast(self, log_entry: dict):
        """
        向所有已连接客户端广播一条日志
        某个客户端推送失败不影响其他客户端
        """
        if not self._clients:
            # 没有客户端时快速返回，避免不必要的序列化
            return
        msg = json.dumps(log_entry, ensure_ascii=False)
        # 记录需要清理的死连接
        dead = set()
        for ws in self._clients:
            try:
                await ws.send_text(msg)
            except Exception:
                # 发送失败（客户端已断开），标记为死连接
                dead.add(ws)
        # 批量清理死连接，避免下次再尝试
        self._clients -= dead


class BroadcastHandler(logging.Handler):
    """
    自定义 logging Handler：每条新日志自动触发广播
    通过 setup_logging() 注册到 root logger，与 FileHandler 并列
    """

    def __init__(self, broadcaster: LogBroadcaster):
        super().__init__()
        # 持有广播器的引用
        self._broadcaster = broadcaster
        # 事件循环引用，在应用启动后通过 set_loop() 注入
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        """
        注入当前事件循环
        必须在 asyncio 事件循环启动后调用（如 FastAPI startup 事件中）
        """
        self._loop = loop

    def emit(self, record: logging.LogRecord):
        """
        每条日志写入时触发此方法
        注意：logging.Handler.emit 可能在非异步上下文中调用，
        所以用 call_soon_threadsafe 将广播任务调度到事件循环
        """
        if self._loop is None or self._loop.is_closed():
            # 事件循环未就绪时直接跳过，不阻塞日志写入
            return
        # 构造与 JsonFormatter 一致的 dict 结构（复用字段提取逻辑）
        entry = {
            "ts": record.created,   # Unix 时间戳（前端可格式化显示）
            "level": record.levelname,
            "module": getattr(record, "module", record.name),
            "event": getattr(record, "event", record.getMessage()),
        }
        # 追加模块扩展字段（与 JsonFormatter 保持完全一致）
        for key in ("session_id", "model", "latency_ms", "input_tokens",
                    "output_tokens", "tool_name", "result_ok", "channel"):
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        # 通过 call_soon_threadsafe 线程安全地将广播任务投入事件循环
        # ensure_future 在指定事件循环中调度协程
        self._loop.call_soon_threadsafe(
            lambda e=entry: asyncio.ensure_future(
                self._broadcaster.broadcast(e), loop=self._loop
            )
        )
