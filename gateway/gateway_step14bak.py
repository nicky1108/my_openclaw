"""
gateway/gateway.py — Gateway 消息路由层
Step 12：Gateway 是整个系统的消息枢纽。

职责：
  1. 接收来自各渠道的消息（WebSocket、HTTP，未来可以是 Telegram Bot 等）
  2. 路由到对应的 Session（根据 session_id 找到正确的 Agent 实例）
  3. 把 Agent 的处理状态和最终回复推送给订阅了该 session 的 WebSocket 客户端

为什么需要 Gateway 层？
  - 把"消息来源"和"消息处理"解耦：
    HTTP 请求、WebSocket 消息——来源不同，但处理逻辑相同（都走 Agent）
  - 统一推送出口：Agent 处理结果只需推送给 Gateway，
    Gateway 负责转发给所有订阅该 session 的客户端
"""

import asyncio               # Python 异步并发库，用于 asyncio.Lock
import json                  # 用于把 Python dict 序列化成 JSON 字符串
from typing import Optional  # Optional[str] = 字符串或 None

from fastapi import WebSocket           # FastAPI 的 WebSocket 连接对象
from core.session_manager import SessionManager  # 会话管理器（Step 10）
from agent import Agent                          # Agent 核心执行循环（Step 06）


class Gateway:
    """
    Gateway：消息路由与推送枢纽。

    核心数据结构：
        _subscribers: dict[str, list[WebSocket]]
            key = session_id，value = 订阅该 session 的 WebSocket 连接列表
            一个 session 可以有多个客户端同时订阅（比如手机和电脑同时查看同一对话）

    工作流程：
        外部消息（HTTP POST / WebSocket JSON）
            ↓
          gateway.send_message(session_id, user_input)
            ↓ 找到对应的 Session（或新建）
            ↓ 向订阅者广播"处理中"状态
            ↓ 调用 agent.run() 处理消息
            ↓ 向订阅者广播"Agent 最终回复"
            ↓ 返回 reply（供 HTTP 接口直接用）
    """

    def __init__(self, session_manager: SessionManager, agent: Agent):
        # 持有 SessionManager 引用，用来根据 session_id 获取或创建 Session
        self.session_manager = session_manager

        # 持有 Agent 引用，用来实际执行"把用户消息变成 Agent 回复"
        # Agent 是无状态的（每次 run() 接收独立的 messages），多个 Gateway 共享没有问题
        self._agent = agent

        # _subscribers：session_id → WebSocket 连接列表
        # 记录哪些客户端正在订阅（监听）某个 session 的消息推送
        self._subscribers: dict[str, list[WebSocket]] = {}

        # asyncio.Lock：异步互斥锁。
        # 为什么需要锁？→ 多个并发请求可能同时修改 _subscribers，
        # asyncio.Lock 确保同一时刻只有一个协程在修改，防止数据竞争。
        self._lock = asyncio.Lock()

    # ─── 核心：发消息给 Agent ──────────────────────────────────────────────

    async def send_message(
        self,
        session_id: str,
        user_input: str,
        source: str = "http",  # 消息来源标识，仅用于调试日志
    ) -> str:
        """
        接收用户消息，交给对应 Session 的 Agent 处理，返回最终回复。
        同时通过 _broadcast 实时推送处理状态和最终回复给 WebSocket 客户端。

        参数：
            session_id: 目标会话 ID（不存在则自动创建）
            user_input: 用户输入的消息文本
            source: 消息来源标识（"http" 或 "websocket"），仅用于日志

        返回：
            str：Agent 的最终文字回复
        """
        # 根据 session_id 获取已有 Session，若不存在则自动创建
        session = self.session_manager.get_or_create(session_id)

        # 向所有订阅者广播"正在处理"状态，让 WebSocket 客户端及时知道消息已收到
        # 为什么广播 status？→ Agent 处理可能花几秒甚至更长时间，
        #                     提前告知客户端"我在处理了"，避免用户以为消息丢失
        await self._broadcast(session_id, {
            "type": "status",          # 消息类型：状态通知
            "status": "processing",    # 当前状态：处理中
            "message": user_input,     # 回显用户原始消息，方便客户端展示"正在处理：xxx"
            "source": source,          # 来源：http 或 websocket
        })

        try:
            # 把用户消息追加到 Session 历史（同时更新 Session 的 last_active_at）
            session.add_user_message(user_input)

            # 向所有订阅者广播用户的原始消息，让多窗口能看到自己发的内容
            await self._broadcast(session_id, {
                "type": "user_message",    # 消息类型：用户消息
                "content": user_input,     # 用户发送的原始内容
                "session_id": session_id,  # 回显 session_id
                "source": source,          # 来源：http 或 websocket
            })

            # 取 Session 的完整消息历史（含 system prompt + 所有对话历史 + 刚追加的用户消息）
            messages = session.get_messages()

            # 调用 Agent 处理这一轮消息
            # on_assistant_message：每当 LLM 返回内容（含中间工具调用轮次）时，写入 Session
            # on_tool_result：每当工具执行完毕时，把结果写入 Session
            # 为什么用回调？→ Agent 不依赖 Session（解耦）；中间消息实时写入，崩溃时不丢数据
            reply = self._agent.run(
                messages=messages,
                on_assistant_message=session.add_assistant_message,
                on_tool_result=session.add_tool_result,
            )

            # 向所有订阅者广播 Agent 的最终回复
            await self._broadcast(session_id, {
                "type": "reply",           # 消息类型：Agent 最终回复
                "content": reply,          # Agent 回复的文字内容
                "session_id": session_id,  # 回显 session_id，方便客户端匹配
            })

            return reply  # 返回给调用方（HTTP 接口需要把 reply 写入响应体）

        except Exception as e:
            # 出错时广播错误信息，让 WebSocket 客户端知道发生了什么
            error_msg = f"处理失败: {str(e)}"
            await self._broadcast(session_id, {
                "type": "error",        # 消息类型：错误
                "message": error_msg,   # 错误描述文字
            })
            raise  # 重新抛出，让上层（HTTP 路由函数）处理（返回 500 状态码）

    # ─── 订阅管理 ──────────────────────────────────────────────────────────

    async def subscribe(self, session_id: str, websocket: WebSocket):
        """
        注册 WebSocket 客户端，订阅某个 session 的消息推送。
        订阅后，Gateway 每次广播该 session 的消息时，都会发给这个 WebSocket 连接。

        参数：
            session_id: 要订阅的会话 ID
            websocket: 客户端的 WebSocket 连接对象
        """
        # 加锁：防止并发订阅时多个协程同时修改 _subscribers（数据竞争）
        async with self._lock:
            if session_id not in self._subscribers:
                # 第一次有客户端订阅这个 session，初始化空列表
                self._subscribers[session_id] = []
            # 把这条 WebSocket 连接加入订阅列表
            self._subscribers[session_id].append(websocket)
        print(f"[Gateway] 客户端订阅 session: {session_id}，"
              f"当前订阅数: {len(self._subscribers[session_id])}")

    async def unsubscribe(self, session_id: str, websocket: WebSocket):
        """
        取消 WebSocket 客户端的订阅（从 _subscribers 中移除）。
        通常在以下场景调用：
        - WebSocket 连接断开（客户端关闭浏览器、网络中断等）
        - _broadcast 检测到死连接时自动调用
        """
        async with self._lock:
            if session_id in self._subscribers:
                try:
                    # 移除指定的 WebSocket 对象
                    self._subscribers[session_id].remove(websocket)
                except ValueError:
                    # 连接已经不在列表里（可能被 _broadcast 的清理逻辑先移除了），忽略
                    pass
        print(f"[Gateway] 客户端取消订阅 session: {session_id}")

    # ─── 广播（私有方法）─────────────────────────────────────────────────────

    async def _broadcast(self, session_id: str, message: dict):
        """
        向订阅了某个 session 的所有 WebSocket 客户端推送消息。

        参数：
            session_id: 目标会话 ID
            message: 要推送的消息（Python dict，内部序列化成 JSON 字符串发送）

        细节：
        - 如果没有订阅者，直接返回（HTTP 请求时通常没有 WebSocket 订阅，完全正常）
        - 推送失败（连接已断开）的客户端标记后统一清理，不影响其他客户端
        """
        # 取出订阅这个 session 的 WebSocket 列表（不存在则返回空列表）
        subscribers = self._subscribers.get(session_id, [])
        if not subscribers:
            # 没有任何 WebSocket 订阅者，直接返回（HTTP 接口时正常走到这里）
            return

        # 把 Python dict 序列化成 JSON 字符串发送（WebSocket 以文本帧传输）
        # ensure_ascii=False：中文字符直接输出，不转义成 \uXXXX
        text = json.dumps(message, ensure_ascii=False)

        # 先收集所有推送失败的连接，遍历完再统一清理
        # 为什么不在遍历中直接清理？→ 遍历 list 过程中修改 list 会导致跳项或 IndexError
        dead_connections = []

        for ws in subscribers:
            try:
                # 向单个 WebSocket 客户端发送文本帧（JSON 字符串）
                await ws.send_text(text)
            except Exception:
                # 发送失败 → 这个连接已断开（客户端关闭了窗口或网络中断）
                dead_connections.append(ws)  # 标记为待清理

        # 统一清理所有已断开的 WebSocket 连接
        for ws in dead_connections:
            await self.unsubscribe(session_id, ws)
