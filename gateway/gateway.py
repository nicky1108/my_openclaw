"""
gateway/gateway.py -- Gateway 消息路由层
Step 12：Gateway 是整个系统的消息枢纽。
Upgrade 02：新增 stream_message() 方法，支持流式推送（逐 token 通过 WebSocket 发给前端）
Upgrade 03：新增启动恢复功能，服务启动时从磁盘恢复历史 Session
Upgrade 06：接入新协议帧 + 审批等待机制
Upgrade 08：新增独立渠道消息路由 handle_channel_message() + 渠道专属 System Prompt
Step 66：新增 Human Delay 模拟打字延迟 + Image Sanitization 图片安全清洗
Step 71：新增 Session Lock，防止同一 Session 被并发处理

职责：
  1. 接收来自各渠道的消息（WebSocket、HTTP，钉钉等外部渠道）
  2. 路由到对应的 Session（根据 session_id 找到正确的 Agent 实例）
  3. 把 Agent 的处理状态和最终回复推送给订阅了该 session 的 WebSocket 客户端
  4. Upgrade02：支持流式推送（stream_message），逐 token 通过 WebSocket 实时发送
  5. Upgrade03：服务启动时调用 session_manager.initialize() 恢复历史 Session
  6. Upgrade06：接入新协议帧（ReqFrame/ResFrame/EventFrame），实现审批等待机制
  7. Upgrade08：渠道消息走独立路由路径，注入渠道专属 System Prompt
  8. Step 66：发送回复前应用 Human Delay 模拟打字延迟
  9. Step 66：入站图片清洗（格式转换 + 大小压缩 + Prompt Injection 检测）
"""

import asyncio               # Python 异步并发库，用于 asyncio.Lock 和 asyncio.Future
import json                  # 用于把 Python dict 序列化成 JSON 字符串
import logging               # Upgrade08：日志模块（替代部分 print，输出更规范）
import os                    # Upgrade05：读取环境变量 OPENCLAW_TOKEN
from typing import Optional  # Optional[str] = 字符串或 None
from functools import partial  # Upgrade06：用于偏函数绑定，把 gateway 和 session_id 注入 shell_runner

from fastapi import WebSocket           # FastAPI 的 WebSocket 连接对象
from core.session_manager import SessionManager  # 会话管理器（Step 10）
from core.config_loader import get_allowed_origins, load_config  # Upgrade05：读取 CORS 白名单和初始化配置
from core.queue_manager import queue_manager, QueueManager  # Upgrade23：消息队列管理器
from core.message_queue import QueueStrategy, QueuedMessage  # Upgrade23：队列策略和消息类型
from core.hooks import hook_registry, HookEvent, HookContext  # Upgrade25：Hooks 事件体系
from core.identity import resolve_response_prefix             # Upgrade30：回复前缀解析（身份系统）
from core.dedup import MessageDedup                           # Upgrade34：入站消息去重器
from core.debounce import DebounceManager                      # Upgrade35：入站消息防抖器
from agents.human_delay import HumanDelayConfig, apply_delay   # Step 66：Human Delay 模拟打字延迟
from agents.image_sanitization import sanitize_image           # Step 66：图片安全清洗
from agent import Agent                          # Agent 核心执行循环（Step 06）

# -- Step 69 新增：Link 理解 + Channel 活跃追踪 -------------------------------
from tools.link_understanding import enrich_message_links      # Step 69：链接元数据提取
from infra.channel_activity import update_activity              # Step 69：渠道活跃追踪

# -- Step 71 新增：Session Lock（防止同一 Session 被并发处理）------------------
from infra import session_lock                                  # Step 71：Session 级互斥锁

# -- Step 72 新增：多 Agent 路由 -----------------------------------------------
from routing.router import build_router                        # Step 72：路由器工厂函数

# -- 渠道相关 import（Step 15 新增，Upgrade 08 更新）--------------------------
from channels.base import ChannelAdapter                      # 渠道适配器基类
from channels.types import IncomingMessage, OutgoingMessage   # 统一消息格式

# -- Upgrade06 新增：新协议帧 import ------------------------------------------
from gateway.protocol import (
    ReqFrame, ResFrame, EventFrame,
    Method, FrameType, parse_frame
)

logger = logging.getLogger(__name__)     # 当前模块的 logger，方便统一日志管理

# -- Upgrade08 新增：各渠道的 System Prompt 补充片段（渠道专属上下文）-----------
_CHANNEL_PROMPTS: dict[str, str] = {
    "dingtalk": """当前对话来自钉钉渠道。请保持回复简洁，避免使用复杂 Markdown 格式（钉钉只支持有限的 Markdown）。

## 钉钉渠道专属工具

你可以使用 `send_card` 工具发送带按钮的交互卡片：

**适用场景：**
- 任务完成后，给用户提供 2~4 个操作选项（如「查看详情 / 重新生成 / 忽略」）
- 需要用户做简单选择时（不超过 4 个选项）

**使用约定：**
- 卡片是对用户的「提问」，正文说明背景，按钮是可选项
- 用户点击按钮后，按钮文字会发回来，你正常理解并处理即可
- 不要滥用卡片——普通回答用文字，有明确选择操作时再用卡片
- user_id 从当前消息的发送者 ID 获取""",
    "terminal": "",                      # 终端无需特殊约束
}


# -- Upgrade16 新增：消息类型自动检测函数 -----------------------------------------
def _detect_message_type(text: str) -> str:
    """
    自动判断钉钉消息类型。
    含 Markdown 语法标志 → "markdown"；否则 → "text"。

    为什么放在 gateway 而不是让 LLM 决定：
    Markdown 特征字符串明显，字符串检测准确率够用，
    且不消耗 LLM 的决策资源，不增加 System Prompt 长度。
    """
    # Markdown 语法的常见标志（任意一个命中即判定为 Markdown）
    MARKDOWN_HINTS = [
        "# ",    # 标题
        "**",    # 加粗
        "```",   # 代码块
        "- ",    # 无序列表
        "| ",    # 表格
        "\n\n",  # 段落分隔（纯文本通常单换行，Markdown 段落用双换行）
    ]
    # 遍历所有 Markdown 标志，任意一个匹配即返回 "markdown"
    return "markdown" if any(hint in text for hint in MARKDOWN_HINTS) else "text"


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

        # Upgrade30：加载全局配置（包含 identity、messages.response_prefix 等身份系统配置）
        # 在 __init__ 时加载一次，避免每次收消息都重复读文件
        self._config: dict = load_config()

        # _subscribers：session_id → WebSocket 连接列表
        # 记录哪些客户端正在订阅（监听）某个 session 的消息推送
        self._subscribers: dict[str, list[WebSocket]] = {}

        # asyncio.Lock：异步互斥锁。
        # 为什么需要锁？→ 多个并发请求可能同时修改 _subscribers，
        # asyncio.Lock 确保同一时刻只有一个协程在修改，防止数据竞争。
        self._lock = asyncio.Lock()

        # 已注册的渠道适配器字典：{ channel_id: ChannelAdapter }（Step 15 新增）
        # 每个渠道注册后保存在这里，start_channels() 遍历此字典启动所有渠道
        self._channels: dict[str, ChannelAdapter] = {}

        # Upgrade08 新增：独立渠道适配器字典（handle_channel_message 使用）
        # 与 _channels 分开，因为 _channels 是旧模式（set_handler/_dispatch），
        # _channel_adapters 是新模式（on_message 回调 + adapter.send），互不干扰
        self._channel_adapters: dict[str, ChannelAdapter] = {}

        # Upgrade05：是否已打印过 Token 未设置的警告（只打印一次，避免刷屏）
        self._token_warning_printed = False

        # ── Upgrade06 新增：审批等待机制相关数据结构 ────────────────────────────
        # 审批等待表：key = 审批请求 id，value = asyncio.Future（shell_runner 等待用户响应）
        self._approval_futures: dict[str, asyncio.Future] = {}
        # 审批会话映射：key = 审批请求 id，value = session_id（知道推给哪个 session 的客户端）
        self._approval_sessions: dict[str, str] = {}

        # ── Upgrade23 新增：消息防抖器（collect 模式用）───────────────────────────
        self._collect_debouncer = CollectDebouncer(window_ms=2000)  # 2秒防抖窗口

        # Upgrade34 新增：入站消息去重器
        # 从配置读取去重 TTL，默认 20 分钟
        dedup_ttl = self._config.get("dedup", {}).get("ttl_seconds", 1200)
        # 初始化去重器（单实例，跨渠道共享）
        self.dedup = MessageDedup(ttl_seconds=dedup_ttl)

        # Upgrade35 新增：入站消息防抖器
        # 从配置读取防抖窗口，默认 300ms
        debounce_ms = self._config.get("debounce", {}).get("window_ms", 300)
        # 初始化防抖管理器（单实例，跨渠道共享）
        self.debounce = DebounceManager(window_ms=debounce_ms)
        # 注入处理回调（防抖结束后分发消息给 Agent）
        self.debounce.set_handler(self._dispatch_debounced_message)

        # Upgrade36 新增：静默 Token 配置
        # 从配置读取静默标记，默认 "NO_REPLY"，可自定义（如 "SILENT"）
        # 当 LLM 输出此标记时，Gateway 不向渠道发送任何消息
        self.no_reply_token = self._config.get("no_reply_token", "NO_REPLY")

        # ── Step 66 新增：Human Delay 配置 ────────────────────────────────────────
        # 从配置读取打字延迟参数，用于发送回复前模拟打字延迟
        self._human_delay_cfg = HumanDelayConfig.from_config(self._config)

        # ── Step 71 新增：Session Lock 等待队列 ──────────────────────────────────
        # 当某个 session 正在处理消息时，后续消息加入此队列等待
        # 处理完成后自动取出队列中的下一条消息继续处理
        self._session_waiting: dict[str, list] = {}       # session_key → 排队的消息列表

        # ── Step 72 新增：多 Agent 路由器 ─────────────────────────────────────────
        # 根据 config.routing 配置构建路由器（enabled=false 时为 None）
        # 路由器在 __init__ 时构建，避免每条消息重复解析配置
        self._router = build_router(self._config)          # None 或 KeywordRouter/LLMRouter 实例

        # Upgrade37 新增：Typing 状态管理器
        # 从配置读取 typing 设置
        typing_config = self._config.get("typing", {})
        typing_enabled = typing_config.get("enabled", True)
        keepalive_s = typing_config.get("keepalive_seconds", 4)

        # 初始化 Typing 管理器
        from core.typing_indicator import TypingManager
        self.typing_manager = TypingManager(
            enabled=typing_enabled,
            keepalive_s=keepalive_s,
        )

    # ─── Upgrade07 新增：全局广播 event 帧（用于 Skill 热加载通知等场景）─────

    async def broadcast_event(self, event) -> None:
        """
        向所有已连接的 WebSocket 客户端广播 event 帧（跨所有 session）。
        与 _broadcast(session_id, ...) 不同：这里是全局广播，不限 session。
        使用场景：Skill 热加载完成后通知所有前端刷新工具列表。
        """
        import json  # JSON 序列化（用于把 event 帧转字符串发送）
        # 调用 event 对象的 to_json() 方法序列化为 JSON 字符串
        msg = event.to_json()  # EventFrame.to_json() 返回 JSON 字符串
        dead_connections = []   # 收集发送失败的连接（已断开的客户端）
        # 遍历所有 session 的所有 WebSocket 连接
        for session_id, subscribers in list(self._subscribers.items()):
            for ws in list(subscribers):  # 遍历该 session 的订阅者列表
                try:
                    await ws.send_text(msg)  # 向单个 WebSocket 发送文本帧
                except Exception:
                    dead_connections.append((session_id, ws))  # 发送失败标记为待清理
        # 统一清理已断开的连接，避免在遍历中修改列表
        for session_id, ws in dead_connections:
            await self.unsubscribe(session_id, ws)  # 调用已有的取消订阅方法清理

    # ─── Upgrade05 新增：认证检查 ────────────────────────────────────────────

    def _check_auth(self, token: str | None, client_host: str | None) -> bool:
        """
        检查请求是否通过认证。
        规则：
          - localhost / 127.0.0.1 请求：如果环境变量 OPENCLAW_TOKEN 未设置，则免认证（方便本地开发）
          - 非 localhost 请求：必须携带正确的 Bearer Token，否则拒绝
          - OPENCLAW_TOKEN 未设置时：不校验 Token（允许所有请求），打印一次 WARNING 提示
        """
        required_token = os.getenv("OPENCLAW_TOKEN", "")   # 从环境变量读取期望的 Token

        if not required_token:
            # OPENCLAW_TOKEN 未配置：打印一次 WARNING，允许所有请求
            # 这是有意设计：零配置时不强制认证，降低上手门槛；但打印警告提醒用户注意安全
            if not self._token_warning_printed:
                print("[gateway] OPENCLAW_TOKEN 未设置，所有请求均被允许（生产环境请设置此变量）")
                self._token_warning_printed = True  # 标记已打印，后续不再重复
            return True  # 未配置 Token，直接放行

        is_localhost = client_host in ("127.0.0.1", "localhost", "::1")  # 判断是否来自本地

        # 有 Token 要求：必须携带且匹配
        if token == required_token:
            return True   # Token 正确，放行

        print(f"[gateway] Token 校验失败，来自 {client_host} 的请求被拒绝")
        return False  # Token 错误或缺失，拒绝

    # ─── Upgrade06 新增：WebSocket 消息处理入口 ───────────────────────────────

    async def handle_ws_message(self, session_id: str, raw: str) -> None:
        """
        处理 WebSocket 收到的一帧消息。
        按 method 字段分发到对应的处理函数。
        解析失败时回一个 res(ok=False) 帧，不抛异常（防止整个 WebSocket 连接断掉）。
        """
        # 先检查是否是心跳消息（前端发送 {"type": "ping"}）
        # 心跳消息没有 method 字段，直接忽略即可
        try:
            import json
            data = json.loads(raw)
            if data.get("type") == "ping":
                return  # 心跳消息，直接忽略，不处理
        except:
            pass  # JSON 解析失败，继续走正常流程

        frame = parse_frame(raw)  # 把原始字符串解析为 ReqFrame

        if frame is None:
            # 解析失败：发一个没有 id 的错误响应（id 用 "parse_error" 占位）
            err = ResFrame(id="parse_error", ok=False, error="invalid frame: not valid JSON or missing method")
            await self._send_to_session(session_id, err.to_json())
            return  # 提前返回，不继续处理

        # 按 method 路由到对应的 handler
        if frame.method == Method.CHAT_SEND:
            await self._handle_chat_send(session_id, frame)          # 发送聊天消息
        elif frame.method == Method.SESSION_LIST:
            await self._handle_session_list(session_id, frame)       # 列出 Session 列表
        elif frame.method == Method.SESSION_CREATE:
            await self._handle_session_create(session_id, frame)     # 新建 Session
        elif frame.method == Method.SYSTEM_ABORT:
            await self._handle_system_abort(session_id, frame)       # 终止 Agent 执行
        elif frame.method == Method.APPROVAL_RESPOND:
            await self._handle_approval_respond(session_id, frame)   # 用户回应审批请求
        else:
            # 未知 method：返回错误响应，不让前端无声无息地等待
            err = ResFrame(id=frame.id, ok=False, error=f"unknown method: {frame.method}")
            await self._send_to_session(session_id, err.to_json())

    async def _handle_chat_send(self, session_id: str, frame: ReqFrame) -> None:
        """
        处理 chat.send 请求：把用户消息交给 Agent 执行，执行结果以 event 帧推送给客户端。
        注意：立即回一个 res(ok=True) 表示「已收到，正在处理」，Agent 的回复用 event 帧异步推。
        """
        message: str = frame.params.get("message", "").strip()  # 取用户消息内容
        if not message:
            # 消息为空：直接回 res 错误，不启动 Agent
            err = ResFrame(id=frame.id, ok=False, error="message is empty")
            await self._send_to_session(session_id, err.to_json())
            return

        # 立即回「已收到」的 res，前端可以马上把「发送中...」状态切成「等待回复...」
        ack = ResFrame(id=frame.id, ok=True, data={"status": "processing"})
        await self._send_to_session(session_id, ack.to_json())

        # 后台启动 Agent 执行（不 await，否则 WebSocket 的消息循环会被阻塞）
        asyncio.create_task(
            self._run_agent(session_id, message)  # 异步执行 Agent，结果通过 event 帧推送
        )

    async def _handle_session_list(self, session_id: str, frame: ReqFrame) -> None:
        """
        处理 session.list 请求：返回所有 Session 列表。
        """
        sessions = await self.session_manager.list_sessions()  # 获取所有 Session 信息
        res = ResFrame(id=frame.id, ok=True, data={"sessions": sessions})
        await self._send_to_session(session_id, res.to_json())

    async def _handle_session_create(self, session_id: str, frame: ReqFrame) -> None:
        """
        处理 session.create 请求：创建新 Session。
        """
        new_session_id = frame.params.get("session_id") or str(uuid.uuid4())[:8]  # 生成新 Session ID
        session = await self.session_manager.get_or_create(new_session_id)  # 创建 Session
        res = ResFrame(id=frame.id, ok=True, data={"session_id": new_session_id})
        await self._send_to_session(session_id, res.to_json())

    async def _handle_system_abort(self, session_id: str, frame: ReqFrame) -> None:
        """
        处理 system.abort 请求：终止当前 Agent 执行。
        当前实现：推送一个事件通知前端，实际中止逻辑需配合 Agent 的取消机制。
        """
        # 推送中止事件
        event = EventFrame(
            event_type=Method.SYSTEM_ABORT,
            data={"message": "Agent 执行已中止"},
            session_id=session_id
        )
        await self._broadcast(session_id, event.to_dict())  # 用 to_dict()，_broadcast 内部会 json.dumps
        # 回响应
        res = ResFrame(id=frame.id, ok=True, data={"status": "aborted"})
        await self._send_to_session(session_id, res.to_json())

    async def _run_agent(self, session_id: str, message: str) -> None:
        """
        异步执行 Agent，把 Agent 的每步输出以 event 帧实时推给前端。
        在 _handle_chat_send 中通过 asyncio.create_task 后台运行，不阻塞消息循环。
        """
        session = await self.session_manager.get_or_create(session_id)  # 获取或创建 Session

        # ── Upgrade27：开始处理用户消息前，记录当前 in-flight 主任务说明 ─────
        # 这样 /btw 旁路调用才能知道主任务是什么
        session.in_flight_prompt = message

        # ── 记忆注入：根据用户消息内容更新 System Prompt 里的相关记忆块 ──────
        self.session_manager.inject_relevant_memory(session, message)

        session.add_user_message(message)                          # 把用户消息加入对话历史
        await self.session_manager.flush_session(session)          # 用户消息立即写盘

        # 广播用户消息给前端（让 Web UI 显示用户发的内容）
        await self._broadcast(session_id, {
            "type": "user_message",
            "content": message,
            "session_id": session_id,
        })

        # 推送「开始处理」事件，让前端显示加载动画
        thinking_event = EventFrame(
            event_type=Method.AGENT_THINKING,
            data={"status": "start"},
            session_id=session_id
        )
        await self._broadcast(session_id, thinking_event.to_dict())  # 用 to_dict()，_broadcast 内部会 json.dumps

        # ── Upgrade06：临时替换 shell_runner 的 handler，注入 gateway 和 session_id ──
        from tools.shell_runner import execute_shell_handler  # 导入原始 handler
        # 创建绑定了当前 session_id 和 gateway 的偏函数
        bound_handler = partial(execute_shell_handler, gateway=self, session_id=session_id)
        # 临时替换注册表中的 handler（Agent 执行完后会恢复）
        # ToolRegistry 使用 _tools 存储 handler，不是 _handlers
        original_handler = self._agent.registry._tools.get("execute_command")
        # register(name, handler, base_dir, description, parameters)
        # 注意：description 和 parameters 要用关键字参数传递
        self._agent.registry.register(
            name="execute_command",
            handler=bound_handler,
            base_dir="",
            description="执行 shell 命令（支持审批机制）",
            parameters=[
                {"name": "command", "type": "string", "description": "要执行的命令"},
                {"name": "explanation", "type": "string", "description": "命令用途说明（用于审批弹窗）"},
            ]
        )

        try:
            # 执行 Agent 主循环
            # Agent.run() 接受：messages, on_assistant_message, on_tool_result
            # 注意：没有 on_tool_call 参数，工具调用事件由 on_tool_result 间接触发

            # Upgrade10：compaction 回调，广播事件通知前端
            async def on_compaction(compacted_messages):
                session.messages = compacted_messages
                await self.session_manager.flush_session(session)
                # 广播 compaction 事件
                compaction_event = EventFrame(
                    event_type="compaction",
                    data={"status": "completed", "message": "对话历史已自动压缩"},
                    session_id=session_id
                )
                await self._broadcast(session_id, compaction_event.to_dict())

            reply = await self._agent.run(
                messages=session.get_messages(),
                on_assistant_message=lambda msg: None,   # assistant 消息已由 Agent 内部处理
                on_tool_result=lambda msg: None,         # 工具结果已由 Agent 内部处理
                on_compaction=on_compaction,             # Upgrade10：compaction 回调
            )

            session.add_assistant_message(reply)   # 把 Agent 回复加入对话历史
            await self.session_manager.flush_session(session)  # Agent 回复立即写盘

            # Upgrade30：解析 WebSocket 渠道的回复前缀
            # 渠道 ID 为 "websocket"（与钉钉等外部渠道区分），只查渠道级和全局配置
            # Web UI 默认 response_prefix 配置为空或不配置时不加前缀，按需在 config.json 开启
            ws_prefix = resolve_response_prefix(config=self._config, channel="websocket")
            reply_content = f"{ws_prefix} {reply}" if ws_prefix else reply  # 有前缀则拼接，否则原样

            # 推送最终回复（reply_content 已含可选前缀）
            reply_event = EventFrame(
                event_type=Method.AGENT_REPLY,
                data={"content": reply_content},  # 使用处理过前缀的内容推送给前端
                session_id=session_id
            )
            await self._broadcast(session_id, reply_event.to_dict())  # 用 to_dict()，_broadcast 内部会 json.dumps

            # ── Upgrade25：触发 MESSAGE_SENT（消息已发出，发后通知）─────────────────
            sent_ctx = HookContext(
                event=HookEvent.MESSAGE_SENT,
                session_id=session_id,
                message_content=reply,  # Agent 的回复内容
            )
            await hook_registry.emit(HookEvent.MESSAGE_SENT, sent_ctx)  # 不检查 cancelled，消息已发不可撤回

            # Upgrade45C：WebSocket 渠道也需要生成话题标题
            # 条件：首轮对话（只有 system + user + assistant 3条消息）+ topic 功能启用
            topic_enabled = self._config.get("topic", {}).get("enabled", True)
            is_first_turn = len(session.messages) == 3  # system + user + assistant = 3条
            if is_first_turn and topic_enabled:
                asyncio.create_task(
                    self._update_session_topic(
                        session_key=session_id,
                        user_message=message,
                        assistant_reply=reply,
                    )
                )

        except Exception as e:
            # Agent 执行出错：推送错误事件，不让前端无声无息地等待
            error_event = EventFrame(
                event_type="agent.error",
                data={"message": str(e)},
                session_id=session_id
            )
            await self._broadcast(session_id, error_event.to_dict())  # 用 to_dict()，_broadcast 内部会 json.dumps
        finally:
            # 恢复原始 handler
            # ToolRegistry 使用 _tools 存储 handler，不是 _handlers
            if original_handler:
                self._agent.registry._tools["execute_command"] = original_handler

            # ── Upgrade27：主任务处理完成后，清空 in_flight_prompt ─────────────────
            session.in_flight_prompt = None

    # ─── Upgrade06 新增：审批请求和响应处理 ────────────────────────────────────

    async def request_approval(self, session_id: str, command: str, explanation: str) -> bool:
        """
        向前端推送审批请求事件，然后挂起等待用户响应。
        - 由 shell_runner.py 调用：遇到不在白名单的命令时调用此方法
        - 内部创建一个 asyncio.Future，等用户点「允许/拒绝」后 Future 被 set_result
        - 超时 60 秒后自动返回 False（视为拒绝），防止 Agent 永远挂起

        返回 True 表示用户允许，False 表示用户拒绝或超时。
        """
        import uuid
        approval_id = str(uuid.uuid4())  # 生成唯一审批 ID，用于前端弹窗和响应配对

        # 创建 Future：shell_runner 在这里 await，等待前端用户点击
        loop = asyncio.get_event_loop()
        future: asyncio.Future = loop.create_future()  # 创建空的 Future，稍后 set_result

        # 把 Future 和 session 信息注册到等待表
        self._approval_futures[approval_id] = future    # 保存 Future，等响应时用
        self._approval_sessions[approval_id] = session_id  # 记录归属 Session

        # 向前端推送审批请求 event 帧
        approval_event = EventFrame(
            event_type=Method.APPROVAL_REQUEST,
            data={
                "approval_id": approval_id,   # 前端响应时要带上这个 id
                "command": command,           # 要执行的命令（显示在弹窗里）
                "explanation": explanation,   # 命令用途说明
            },
            session_id=session_id
        )
        await self._broadcast(session_id, approval_event.to_dict())  # 用 to_dict()，_broadcast 内部会 json.dumps

        try:
            # await 等待 Future 被 set_result（最多等 60 秒）
            result = await asyncio.wait_for(future, timeout=60.0)
            return result  # True = 允许，False = 拒绝
        except asyncio.TimeoutError:
            # 60 秒内用户没有响应：视为拒绝，防止 Agent 永远挂起
            print(f"[gateway] 审批请求 {approval_id} 超时（60s），自动拒绝")
            return False
        finally:
            # 无论结果如何，清理等待表（避免内存泄漏）
            self._approval_futures.pop(approval_id, None)
            self._approval_sessions.pop(approval_id, None)

    async def _handle_approval_respond(self, session_id: str, frame: ReqFrame) -> None:
        """
        处理前端发来的 approval.respond 帧（用户点了「允许」或「拒绝」）。
        把用户的选择写入对应 Future，解除 request_approval 的挂起状态。
        """
        approval_id: str = frame.params.get("approval_id", "")   # 取审批 ID
        approved: bool = frame.params.get("approved", False)      # 取用户选择

        future = self._approval_futures.get(approval_id)          # 找到对应的 Future
        if future is None:
            # 找不到：可能已超时或已响应，回一个错误告知前端
            err = ResFrame(id=frame.id, ok=False, error=f"approval_id {approval_id} not found or already responded")
            await self._send_to_session(session_id, err.to_json())
            return

        if not future.done():
            future.set_result(approved)  # 设置 Future 结果，唤醒等待的 request_approval

        # 回一个 res 告知前端「已收到你的选择」
        ok_res = ResFrame(id=frame.id, ok=True, data={"approval_id": approval_id, "approved": approved})
        await self._send_to_session(session_id, ok_res.to_json())

    async def _send_to_session(self, session_id: str, message: str) -> None:
        """
        向指定 session 的所有订阅者发送消息（字符串格式）。
        与 _broadcast 的区别：_broadcast 接收 dict，此方法接收已序列化的 JSON 字符串。
        """
        subscribers = self._subscribers.get(session_id, [])
        if not subscribers:
            return  # 没有订阅者，直接返回

        dead_connections = []
        for ws in subscribers:
            try:
                await ws.send_text(message)  # 发送文本帧
            except Exception:
                dead_connections.append(ws)  # 标记为待清理

        # 清理断开的连接
        for ws in dead_connections:
            await self.unsubscribe(session_id, ws)

    # ─── 核心：发消息给 Agent ──────────────────────────────────────────────

    async def send_message(
        self,
        session_id: str,
        user_input: str,
        source: str = "http",  # 消息来源标识，仅用于调试日志
        token: str | None = None,        # Upgrade05：认证 Token（HTTP 方式传入）
        client_host: str = "127.0.0.1",  # Upgrade05：客户端 IP，用于认证判断
        group_context: str = "",         # Step 62：群聊上下文（注入 System Prompt）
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
        # Upgrade05：认证检查，Token 校验失败时直接返回错误
        if not self._check_auth(token, client_host):
            return "[认证失败] Token 校验未通过，请检查 OPENCLAW_TOKEN 配置"

        # 根据 session_id 获取已有 Session，若不存在则自动创建
        # Upgrade03：get_or_create 改为 async，需要 await
        session = await self.session_manager.get_or_create(session_id)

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
            # ── Upgrade04 新增：相关性记忆注入 ──────────────────────────────────────
            # 在用户消息加入历史之前，先根据用户消息内容更新 System Prompt 里的相关记忆块
            # 为什么在 add_user_message 之前？→ 注入的是 system 消息（messages[0]），
            # 与追加用户消息（append messages[-1]）不冲突，顺序不影响结果
            self.session_manager.inject_relevant_memory(session, user_input)  # Upgrade04：相关性记忆注入

            # ── Step 62 新增：群聊上下文注入 ───────────────────────────────────────
            # 如果有群聊背景，注入到 System Prompt 开头（让 LLM 理解群聊背景）
            if group_context:
                self.session_manager.inject_group_context(session, group_context)

            # 把用户消息追加到 Session 历史（同时更新 Session 的 last_active_at）
            session.add_user_message(user_input)
            # Upgrade03 新增：用户消息立即写盘，防止服务崩溃丢失
            await self.session_manager.flush_session(session)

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
            # Upgrade 01：agent.run() 改为 async def，需要 await 调用
            # Upgrade 03：回调函数改为 async，支持写盘操作
            async def on_assistant_message(msg):
                """
                Assistant 回复生成后的回调。
                Upgrade03 改为 async：追加消息后立即写盘，防止 LLM 生成中途崩溃丢消息。
                """
                if isinstance(msg, dict) and msg.get("content"):
                    session.add_assistant_message(msg)   # 追加文字回复到 Session 历史
                # 如果有 tool_calls，assistant 消息里的 tool_calls 也要存入 messages
                # （tool_calls 字段直接存在 messages 列表里，供下一轮 LLM 读取）
                if isinstance(msg, dict) and msg.get("tool_calls"):
                    # assistant 消息已由 agent.py 追加到内部 current_messages，这里同步到 Session
                    session.messages.append(msg)
                await self.session_manager.flush_session(session)   # Upgrade03 新增：assistant 消息写盘

            async def on_tool_result(msg):
                """
                工具执行完成后的回调。
                Upgrade03 改为 async：追加工具结果后立即写盘，防止工具执行中途崩溃丢结果。
                """
                if isinstance(msg, dict) and msg.get("content"):
                    session.add_tool_result(
                        tool_call_id=msg.get("tool_call_id", ""),  # 对应 assistant 消息里的 tool_calls[i].id
                        content=msg.get("content", ""),            # 工具执行结果字符串
                    )
                await self.session_manager.flush_session(session)   # Upgrade03 新增：工具结果写盘

            async def on_compaction(compacted_messages):
                """
                Upgrade10 新增：对话历史被压缩时的回调。
                更新 Session 的 messages，广播事件通知前端，并持久化。
                """
                # 广播 compaction 事件通知前端
                await self._broadcast(session_id, {
                    "type": "compaction",
                    "status": "completed",
                    "message": "对话历史已自动压缩，继续对话不受影响",
                    "session_id": session_id,
                })
                # 更新 Session 的 messages
                session.messages = compacted_messages
                await self.session_manager.flush_session(session)

            reply = await self._agent.run(
                messages=messages,
                on_assistant_message=on_assistant_message,
                on_tool_result=on_tool_result,
                on_compaction=on_compaction,  # Upgrade10：传入 compaction 回调
            )

            # Upgrade30：解析 WebSocket 渠道回复前缀，与 _run_agent 保持一致
            ws_prefix = resolve_response_prefix(config=self._config, channel="websocket")
            reply_with_prefix = f"{ws_prefix} {reply}" if ws_prefix else reply  # 有前缀则拼接

            # ── Step 66 新增：Human Delay（WebSocket 渠道发送前延迟）──────────────
            # 让 AI 回复不是瞬间出现，更自然
            await apply_delay(reply, self._human_delay_cfg)

            # 向所有订阅者广播 Agent 的最终回复（已含可选前缀）
            await self._broadcast(session_id, {
                "type": "reply",                  # 消息类型：Agent 最终回复
                "content": reply_with_prefix,     # 含前缀的回复内容（无前缀时与原始 reply 相同）
                "session_id": session_id,         # 回显 session_id，方便客户端匹配
            })

            # ── Upgrade04 新增：自动 flush 检查 ─────────────────────────────────────
            # 每轮完成后检查 Session 的总 token 数，超出阈值时自动触发记忆整理
            FLUSH_THRESHOLD = 60000  # token 数阈值，超过此值触发 flush（约 60K tokens）

            try:
                import tiktoken
                enc = tiktoken.get_encoding("cl100k_base")
                # 计算所有消息的总 token 数（把所有消息 content 拼接后计算）
                all_content = " ".join(
                    msg.get("content", "") or ""
                    for msg in session.get_messages()
                )
                total_tokens = len(enc.encode(all_content))

                if total_tokens >= FLUSH_THRESHOLD:
                    print(f"[Gateway] 触发自动记忆 flush，当前 token 数：{total_tokens}")
                    # 调用 memory_flush_recent：用当前完整对话历史让 LLM 总结并写入记忆
                    from core.memory_store import memory_flush_recent
                    written = await memory_flush_recent(session.get_messages(), self._agent._llm_client)

                    if written:
                        # flush 成功后做 compaction：只保留最近 20 条消息，释放 token 空间
                        # 保留 messages[0]（system 消息）和最后 20 条对话（messages[-20:]）
                        session.messages = session.messages[:1] + session.messages[-20:]
                        await self.session_manager.flush_session(session)  # compaction 后立即写盘
                        print(f"[Gateway] compaction 完成，消息截断至 {len(session.messages)} 条")

            except ImportError:
                pass  # tiktoken 未安装时跳过 flush 检查，不影响主流程

            return reply  # 返回给调用方（HTTP 接口需要把 reply 写入响应体）

        except Exception as e:
            # 出错时广播错误信息，让 WebSocket 客户端知道发生了什么
            error_msg = f"处理失败: {str(e)}"
            await self._broadcast(session_id, {
                "type": "error",        # 消息类型：错误
                "message": error_msg,   # 错误描述文字
            })
            raise  # 重新抛出，让上层（HTTP 路由函数）处理（返回 500 状态码）

    # ─── Upgrade02 新增：流式消息处理 ─────────────────────────────────────────

    async def stream_message(
        self,
        session_id: str,
        user_input: str,
        websocket: WebSocket,
        source: str = "websocket",
        token: str | None = None,        # Upgrade05：认证 Token（WebSocket 方式传入）
        client_host: str = "127.0.0.1",  # Upgrade05：客户端 IP
    ) -> None:
        """
        Upgrade02 新增：流式处理用户消息，逐 token 通过 WebSocket 推送给前端。

        和 send_message 的区别：
        - send_message 是非流式的：等 Agent 完成后一次性返回/广播完整回复
        - stream_message 是流式的：调用 agent.stream_turn()，逐 token yield 并实时推送

        为什么 stream_message 直接发给单个 websocket 而不是广播？
        -> 流式推送是针对发起请求的 WebSocket 连接的，逐 token 发送；
           广播给所有订阅者不合适（其他订阅者可能不需要每个 token）。

        参数：
            session_id: 目标会话 ID
            user_input: 用户输入的消息文本
            websocket:  发起请求的 WebSocket 连接（流式推送的目标）
            source:     消息来源标识（默认 "websocket"）
        """
        # Upgrade05：认证检查，Token 校验失败时关闭 WebSocket 连接
        if not self._check_auth(token, client_host):
            await websocket.send_json({"type": "error", "message": "认证失败：Token 校验未通过"})
            return  # 提前返回，不进入消息处理逻辑

        # 获取或创建 Session
        # Upgrade03：get_or_create 改为 async，需要 await
        session = await self.session_manager.get_or_create(session_id)

        try:
            # 追加用户消息到 Session 历史
            session.add_user_message(user_input)
            # Upgrade03 新增：用户消息立即写盘
            await self.session_manager.flush_session(session)

            # 向所有订阅者广播用户消息（让多窗口同步看到）
            await self._broadcast(session_id, {
                "type": "user_message",    # 消息类型：用户消息
                "content": user_input,     # 用户发送的原始内容
                "session_id": session_id,  # 回显 session_id
                "source": source,          # 来源标识
            })

            # 取 Session 的完整消息历史
            messages = session.get_messages()

            # 调用 Agent 的流式方法，逐 token yield
            async for event in self._agent.stream_turn(messages):
                if event["type"] == "text_delta":
                    # 每个文字 token 单独推送一次 WebSocket 消息
                    # 前端收到后追加到聊天框，实现逐字显示效果
                    await websocket.send_json({
                        "type": "text_delta",
                        "delta": event["delta"],
                    })
                elif event["type"] == "tool_start":
                    # 工具开始执行：通知前端显示 loading 状态
                    await websocket.send_json({
                        "type": "tool_start",
                        "tool_name": event["tool_name"],
                    })
                elif event["type"] == "tool_end":
                    # 工具执行完成：通知前端隐藏 loading
                    await websocket.send_json({
                        "type": "tool_end",
                        "tool_name": event["tool_name"],
                        "result": event["result"],
                    })
                elif event["type"] == "done":
                    # 本轮全部完成：通知前端"回复结束"
                    await websocket.send_json({"type": "done"})

            # 流式完成后，把最终的消息列表同步回 Session
            # 为什么要这么做？-> stream_turn() 内部修改了传入的 messages 列表
            # （追加了 assistant 消息和 tool 结果），Session 需要保存这些变化
            # messages 是 session.get_messages() 的浅拷贝，stream_turn 往里追加了新消息
            # 需要把这些新消息同步到 session 里
            current_count = session.get_message_count()   # Session 当前消息数
            new_messages = messages[current_count:]       # 取出 stream_turn 追加的新消息
            for msg in new_messages:
                # 按 role 调用 Session 对应的 add 方法
                if msg.get("role") == "assistant":
                    session.add_assistant_message(msg)     # 追加 assistant 消息（含 tool_calls）
                elif msg.get("role") == "tool":
                    session.add_tool_result(msg)           # 追加 tool 结果消息

        except Exception as e:
            # 出错时发送错误信息给当前 WebSocket
            error_msg = f"处理失败: {str(e)}"
            await websocket.send_json({
                "type": "error",
                "message": error_msg,
            })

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

    # -- Upgrade08 新增：渠道管理方法（独立路由模式）------------------------------

    def register_channel_adapter(self, channel_id: str, adapter: ChannelAdapter) -> None:
        """
        注册渠道 Adapter（Upgrade08 新模式），channel_id 通常就是 adapter.CHANNEL_TYPE。
        与旧的 register_channel() 的区别：不使用 set_handler/_dispatch 模式，
        而是通过 handle_channel_message() + adapter.send() 实现双向通信。
        """
        self._channel_adapters[channel_id] = adapter  # 存入独立渠道字典
        logger.info(f"[Gateway] 注册渠道（新模式）：{channel_id}")

    # -- Upgrade36 新增：NO_REPLY 静默过滤 ------------------------------------------------

    async def send_response(
        self,
        adapter: ChannelAdapter,
        out_msg: OutgoingMessage,
    ) -> bool:
        """
        Upgrade36 新增：向渠道发送回复消息的统一出口。
        在发送前检查 NO_REPLY 标记，避免把静默指令发给用户。

        参数：
            adapter: 渠道适配器实例，用于实际发送消息
            out_msg: 出站消息对象，包含 text、user_id 等字段

        返回：
            bool: True 表示消息已发送，False 表示静默（未发送）
        """
        # 去除首尾空白后检查是否为静默标记
        text = out_msg.text or ""
        stripped = text.strip()

        # 检查是否为 NO_REPLY 标记（LLM 明确表示不需要回复）
        if stripped == self.no_reply_token:
            # LLM 输出了静默标记，不调用渠道 send API，静默处理
            logger.debug(f"[Gateway] NO_REPLY 静默，peer_id={out_msg.user_id}，不发送")
            return False  # 返回 False 表示未发送

        # 也检查 HEARTBEAT_OK（Upgrade 33 引入的心跳完成标记）
        # 心跳任务完成后同样静默处理，不打扰用户
        if stripped == "HEARTBEAT_OK":
            logger.debug(f"[Gateway] HEARTBEAT_OK 静默，不发送")
            return False  # 返回 False 表示未发送

        # 正常消息，调用渠道 send API 发送
        await adapter.send(out_msg)
        return True  # 返回 True 表示已发送

    # -- Upgrade40 新增：主动发消息方法 --------------------------------------------

    async def send_to_peer(
        self,
        provider: str,
        peer_id: str,
        text: str,
        reply_to_id: str = "",
    ) -> str:
        """
        Upgrade40 新增：主动向指定渠道的指定 peer 发送消息。
        供 message 工具调用，与 handle_incoming 处理消息不同，
        这是 Agent 主动发起的通信。

        参数：
            provider: 渠道标识符（如 "telegram"、"dingtalk"）
            peer_id: 接收方 ID（用户 ID 或群组 ID）
            text: 消息文本内容
            reply_to_id: 引用回复的消息 ID（可选）

        返回：
            操作结果字符串（成功或错误信息）
        """
        # 根据 provider 找到对应的渠道适配器
        adapter = self._channel_adapters.get(provider)
        if not adapter:
            # 找不到渠道时返回错误，不抛出异常（工具返回值）
            return f"错误：未找到渠道 provider={provider}"

        # 构造出站消息对象
        out_msg = OutgoingMessage(
            channel_id=provider,
            user_id=peer_id,
            text=text,
            message_type="text",
            reply_to_id=reply_to_id,  # 引用回复时使用
        )

        # 调用 send_response 走 NO_REPLY 过滤等统一出口
        sent = await self.send_response(adapter, out_msg)
        if sent:
            return f"已向 {provider}/{peer_id} 发送消息"
        else:
            return f"消息未发送（可能是 NO_REPLY 标记）"

    async def send_reaction(
        self,
        provider: str,
        peer_id: str,
        message_id: str,
        emoji: str,
    ) -> str:
        """
        Upgrade40 新增：对指定消息添加 emoji 反应。
        Telegram 支持，其他渠道返回不支持提示。

        参数：
            provider: 渠道标识符
            peer_id: 消息所在会话 ID
            message_id: 被反应的消息 ID
            emoji: emoji 表情

        返回：
            操作结果字符串
        """
        # 根据 provider 找到对应的渠道适配器
        adapter = self._channel_adapters.get(provider)
        if not adapter:
            return f"错误：未找到渠道 provider={provider}"

        # 检查渠道是否支持 reaction 功能
        if hasattr(adapter, "send_reaction"):
            # 渠道支持 reaction，调用适配器方法
            try:
                await adapter.send_reaction(
                    chat_id=peer_id,
                    message_id=message_id,
                    emoji=emoji,
                )
                return f"已添加 reaction {emoji} 到消息 {message_id}"
            except Exception as e:
                # 调用失败时返回错误信息，不抛异常
                return f"添加 reaction 失败：{e}"
        else:
            # 渠道不支持 reaction（如钉钉），返回提示
            return f"渠道 {provider} 不支持消息 reaction"

    # -- Upgrade35 新增：防抖消息分发 ----------------------------------------------

    async def _dispatch_debounced_message(self, message: dict) -> None:
        """
        Upgrade35 新增：防抖结束后，分发合并后的消息给 Agent。
        这是 DebounceManager 的回调函数，窗口期结束后被调用。
        Upgrade38 新增：首轮对话完成后，异步生成话题标题。
        Step 71 新增：Session Lock 防止同一 Session 被并发处理。
        """
        # 从消息中提取必要字段
        channel_id = message.get("channel_id", "")
        user_id = message.get("user_id", "")
        text = message.get("text", "")
        # 渠道会话 key：channel_id + user_id
        session_key = f"{channel_id}:{user_id}"

        # ── Step 71 新增：Session Lock 获取锁 ─────────────────────────────────────
        # 同一 session_key 同时只允许一个消息在处理
        # 如果锁被占用，消息加入等待队列，处理完后自动调度
        if not session_lock.acquire(session_key):
            # 锁被占用：当前 session 正在处理另一条消息
            logger.info(
                f"[SessionLock] {session_key[:24]} 正在处理中，消息加入队列"
            )
            # 加入等待队列（按 session_key 分组）
            if session_key not in self._session_waiting:
                self._session_waiting[session_key] = []  # 首次排队，初始化空列表
            self._session_waiting[session_key].append(message)  # 消息入队
            return  # 不继续处理，等锁释放后由 _dispatch_next_waiting 调度

        # 成功获取锁，执行实际的消息处理逻辑
        try:
            await self._process_debounced_message(message, channel_id, user_id, text, session_key)
        finally:
            # ── Step 71：释放锁并检查等待队列 ─────────────────────────────────────
            session_lock.release(session_key)  # 无论成功失败都释放锁

            # 检查此 session 是否有排队的消息，有则调度下一条
            if session_key in self._session_waiting and self._session_waiting[session_key]:
                # 取出队列中的第一条消息（FIFO 顺序）
                next_msg = self._session_waiting[session_key].pop(0)
                # 队列清空后删除 key，防止内存泄漏
                if not self._session_waiting[session_key]:
                    del self._session_waiting[session_key]
                # 用 create_task 异步调度，不阻塞当前 finally 块
                asyncio.create_task(self._dispatch_debounced_message(next_msg))

    async def _process_debounced_message(
        self,
        message: dict,
        channel_id: str,
        user_id: str,
        text: str,
        session_key: str,
    ) -> None:
        """
        Step 71 重构：从 _dispatch_debounced_message 中提取的实际处理逻辑。
        
        与原 _dispatch_debounced_message 的区别：
        - 锁的获取/释放/队列调度在外层 _dispatch_debounced_message 中处理
        - 此方法只负责业务逻辑：查 Adapter、调 Agent、发回复、生话题
        """

        # 获取该渠道的专属 System Prompt（空字符串表示不追加）
        channel_prompt = _CHANNEL_PROMPTS.get(channel_id, "")

        # 找到对应的 Adapter（用于发送回复）
        adapter = self._channel_adapters.get(channel_id)
        if not adapter:
            logger.warning(f"[Gateway] 防抖后找不到 channel_id={channel_id} 的 Adapter，消息丢弃")
            return  # 没有注册的 Adapter，丢弃消息

        # Upgrade38：检测是否是首轮对话（用于触发话题标题生成）
        # 获取 session，判断当前消息数量（只有 system 消息时为首轮）
        session = await self.session_manager.get_or_create(session_key)
        # 首轮定义：只有 system 消息（messages[0]）或 session.topic 尚未设置
        is_first_turn = (
            session.topic is None and  # 话题尚未生成
            len([m for m in session.messages if m.get("role") != "system"]) == 0  # 无非 system 消息
        )

        try:
            # Upgrade37：开始 Typing 指示（在处理前启动）
            # 检查渠道是否有 send_typing 方法
            if hasattr(adapter, "send_typing"):
                await self.typing_manager.start(
                    peer_id=user_id,
                    send_typing_fn=lambda: adapter.send_typing(user_id),
                )

            # ── Step 72 新增：多 Agent 路由 ──────────────────────────────────────
            # 根据路由结果决定额外注入哪个 Agent 的 system_prompt 和模型配置
            routing_cfg = self._config.get("routing", {})  # 读取 routing 配置块

            if self._router and routing_cfg.get("enabled", False):
                # 路由器已启用，根据消息内容选择最合适的 Agent
                # KeywordRouter.route 是同步的，LLMRouter.route 是异步的
                # 用 isinstance 判断是否需要 await，保持两种路由器的统一调用方式
                from routing.router import LLMRouter       # 延迟导入，避免循环依赖
                if isinstance(self._router, LLMRouter):
                    agent_id = await self._router.route(text)  # LLM 分类是异步操作
                else:
                    agent_id = self._router.route(text)        # 关键词匹配是同步操作

                # 读取被路由到的 Agent 的配置
                agent_cfg = routing_cfg.get("agents", {}).get(agent_id, {})

                # Agent 可指定不同的模型（如 code-agent 用 claude-opus，writing-agent 用 sonnet）
                # None 表示使用 Gateway 的默认模型
                model_override = agent_cfg.get("model")                       # 模型覆盖（可 None）
                # Agent 专属的额外 System Prompt（追加到渠道 prompt 之后）
                agent_extra_prompt = agent_cfg.get("system_prompt_extra", "")  # 额外提示词

                logger.info(
                    f"[Router] → {agent_id}"
                    f"（model: {model_override or 'default'}）"
                )

                # 合并渠道 prompt 和 Agent 专属 prompt（用双换行分隔，保持可读性）
                if agent_extra_prompt:
                    # channel_prompt 可能为空，不为空时用换行拼接
                    channel_prompt = (
                        f"{channel_prompt}\n\n{agent_extra_prompt}"
                        if channel_prompt
                        else agent_extra_prompt
                    )
            else:
                # 路由未启用，不覆盖模型，只使用渠道 prompt
                model_override = None  # 不覆盖模型，使用 _agent_runner 的默认模型

            # 调用 Agent 处理（注入渠道 prompt + Agent 专属 prompt）
            reply = await self._agent_runner(
                session_key=session_key,
                user_message=text,
                extra_system_prompt=channel_prompt,
                channel_id=channel_id,
                channel_adapter=adapter,
            )
            # 自动检测回复内容是否含 Markdown 语法，选择对应消息类型
            detected_type = _detect_message_type(reply)  # "text" 或 "markdown"
            out_msg = OutgoingMessage(
                channel_id=channel_id,
                user_id=user_id,
                text=reply,
                message_type=detected_type,
            )
            # Upgrade36：使用 send_response 统一出口，自动过滤 NO_REPLY
            await self.send_response(adapter, out_msg)

            # Upgrade38：首轮对话完成后，异步生成话题标题（不阻塞主流程）
            # 条件：首轮对话 + topic 功能启用 + 回复不是 NO_REPLY
            topic_enabled = self._config.get("topic", {}).get("enabled", True)
            if is_first_turn and topic_enabled and reply.strip() != self.no_reply_token:
                # 异步触发话题生成，不等待结果（话题生成比较慢，不能阻塞回复）
                asyncio.create_task(
                    self._update_session_topic(
                        session_key=session_key,
                        user_message=text,
                        assistant_reply=reply,
                    )
                )
        except Exception as e:
            logger.error(f"[Gateway] 防抖后处理消息失败：{e}", exc_info=True)
            # 发送友好的错误提示
            error_msg = OutgoingMessage(
                channel_id=channel_id,
                user_id=user_id,
                text="抱歉，处理您的请求时出现了问题，请稍后再试。",
            )
            # 错误提示不走 send_response 的 NO_REPLY 过滤，直接发送
            await adapter.send(error_msg)  # 发送错误提示到渠道
        finally:
            # Upgrade37：无论成功还是失败，处理完成后停止 Typing
            await self.typing_manager.stop(peer_id=user_id)

    async def _update_session_topic(
        self,
        session_key: str,
        user_message: str,
        assistant_reply: str,
    ) -> None:
        """
        Upgrade38 新增：异步生成话题标题并更新到 session。
        在首轮对话完成后由 _dispatch_debounced_message 调用。
        """
        from core.topic import generate_topic  # 延迟导入，避免循环依赖

        logger.info(f"[Topic] 开始为 session_id={session_key} 生成话题")

        # 调用话题生成器，使用 Agent 的 LLM 客户端
        topic = await generate_topic(
            llm_client=self._agent.llm_client,
            user_message=user_message,
            assistant_reply=assistant_reply,
        )

        logger.info(f"[Topic] 生成结果: {topic}")

        if topic:
            # 把生成的话题标题写入 session
            session = await self.session_manager.get_or_create(session_key)
            if session:
                session.topic = topic  # 设置话题标题
                # 持久化（让 Web UI 和重启后都能看到标题）
                await self.session_manager.flush_session(session)
                logger.info(f"[Topic] session_id={session_key} 话题已保存：{topic}")
        else:
            logger.warning(f"[Topic] session_id={session_key} 话题生成失败或为空")

    async def _agent_runner(
        self,
        session_key: str,
        user_message: str,
        extra_system_prompt: str = "",
        channel_id: str = "",              # Upgrade16 新增：渠道 ID，用于设置 context
        channel_adapter: ChannelAdapter = None,  # Upgrade16 新增：渠道 Adapter，用于设置 context
    ) -> str:
        """
        简化的 Agent 执行方法（供 handle_channel_message 调用）。
        与 send_message 的区别：
          - 不广播 WebSocket 事件（渠道消息不走 WebSocket）
          - 支持注入额外的 System Prompt（渠道专属提示词）
          - 更轻量，只关心"用户消息进、Agent 回复出"
        """
        session = await self.session_manager.get_or_create(session_key)  # 获取或创建 Session

        # Upgrade16：设置 tool_registry 的 context（供 send_card 等工具使用）
        # context 包含：channel_adapter、channel_id、session_key、session_manager
        # Upgrade39：新增 session_manager 注入，供 session_status/sessions_list/sessions_history 工具使用
        self._agent.registry.set_context({
            "channel_adapter": channel_adapter,  # 当前渠道的 Adapter 实例
            "channel_id": channel_id,            # 当前渠道标识符
            "session_key": session_key,          # 当前会话 key
            "session_manager": self.session_manager,  # [Upgrade39] 会话管理器，供 session 工具使用
        })

        # 如果有渠道专属 System Prompt，追加到 Session 的 system 消息中
        if extra_system_prompt:
            messages = session.get_messages()       # 获取完整消息历史
            if messages and messages[0].get("role") == "system":
                # 在已有 system prompt 后追加渠道专属内容（用换行隔开）
                original_prompt = messages[0]["content"]
                if extra_system_prompt not in original_prompt:
                    # 避免重复追加（多轮对话中 system prompt 只需注入一次）
                    messages[0]["content"] = original_prompt + "\n\n" + extra_system_prompt

        # 注入相关记忆（与 send_message 一致的逻辑）
        self.session_manager.inject_relevant_memory(session, user_message)

        # 把用户消息追加到 Session 历史
        session.add_user_message(user_message)
        await self.session_manager.flush_session(session)  # 用户消息立即写盘

        # 取完整消息历史，调用 Agent 处理
        messages = session.get_messages()

        # 定义回调函数（写入 Session 并持久化）
        async def on_assistant_message(msg):
            """assistant 消息生成后的回调：写入 Session 并持久化。"""
            if isinstance(msg, dict) and msg.get("content"):
                session.add_assistant_message(msg)
            if isinstance(msg, dict) and msg.get("tool_calls"):
                session.messages.append(msg)
            await self.session_manager.flush_session(session)

        async def on_tool_result(msg):
            """工具执行完成后的回调：写入 Session 并持久化。"""
            if isinstance(msg, dict) and msg.get("content"):
                session.add_tool_result(
                    tool_call_id=msg.get("tool_call_id", ""),
                    content=msg.get("content", ""),
                )
            await self.session_manager.flush_session(session)

        async def on_compaction(compacted_messages):
            """Upgrade10 新增：对话历史被压缩时的回调。"""
            session.messages = compacted_messages
            await self.session_manager.flush_session(session)

        reply = await self._agent.run(
            messages=messages,
            on_assistant_message=on_assistant_message,
            on_tool_result=on_tool_result,
            on_compaction=on_compaction,  # Upgrade10：传入 compaction 回调
        )

        return reply                               # 返回 Agent 的文本回复

    async def handle_channel_message(self, message: IncomingMessage) -> None:
        """
        处理来自渠道的入站消息（独立路由路径）。
        Upgrade35：新增去重 + 防抖流程。
        Step 66：新增图片安全清洗。
        Step 69：新增 Channel 活跃追踪 + Link 理解。
        与 WebSocket 消息走完全独立的路径：
          - 会话隔离：用 f"{channel_id}:{user_id}" 作为 session_key，与浏览器会话分开
          - 渠道专属 System Prompt：在 Agent 运行前注入渠道上下文
          - 回复通过 channel Adapter.send() 发出，不走 WebSocket

        独立路由的好处：
          1. 钉钉会话和浏览器会话不会互相污染（各自有独立的对话历史）
          2. 渠道特定的提示词（如「回复简洁」）只影响该渠道，不影响浏览器对话
          3. 未来给渠道做限流、鉴权、消息队列都可以在这里加，不影响 WebSocket 路径
        """
        channel_id = message.channel_id            # 渠道标识（如 "dingtalk"）
        # 渠道会话 key：channel_id + user_id，保证钉钉 A 用户和浏览器 A 用户是不同会话
        session_key = f"{channel_id}:{message.user_id}"

        # ── Step 69 新增：Channel 活跃追踪 ───────────────────────────────────────
        # 每次收到消息立即记录活跃时间，后续 Heartbeat 据此决定是否跳过
        try:
            update_activity(channel_id)             # 更新该渠道的最后活跃时间到 SQLite
            logger.debug(f"[Gateway] 更新渠道活跃记录: {channel_id}")
        except Exception as e:
            # 活跃追踪失败不应影响正常消息处理，仅记录警告
            logger.warning(f"[Gateway] 更新渠道活跃记录失败: {e}")

        # ── Step 69 新增：Link 理解（在图片清洗之前，处理文本 URL）───────────────
        # 检测消息文本中的 URL，提取元数据并追加到消息末尾
        link_cfg = self._config.get("link_understanding", {})
        if link_cfg.get("enabled", True) and message.text:
            try:
                # 并发提取所有 URL 的 og/meta 元数据，超时不阻塞
                enriched_text = await enrich_message_links(message.text, config=self._config)
                if enriched_text != message.text:
                    # 有新增摘要内容才替换，避免无谓的对象重建
                    message = IncomingMessage(
                        channel_id=message.channel_id,
                        user_id=message.user_id,
                        text=enriched_text,
                        message_id=getattr(message, "message_id", None),
                        bot_id=getattr(message, "bot_id", None),
                        raw=getattr(message, "raw", None),
                        attachments=getattr(message, "attachments", None),
                    )
                    logger.info(f"[Gateway] Link 理解：消息追加了链接摘要")
            except Exception as e:
                # Link 理解失败不应影响消息处理，仅记录警告
                logger.warning(f"[Gateway] Link 理解失败: {e}")

        # ── Step 66 新增：图片安全清洗 ───────────────────────────────────────────
        # 如果入站消息包含附件（图片），进行安全清洗
        attachments = getattr(message, "attachments", None) or []
        if attachments:
            sanitize_warnings = []                  # 收集所有清洗警告
            processed_attachments = []              # 处理后的附件列表

            for attachment in attachments:
                att_type = attachment.get("type", "") if isinstance(attachment, dict) else ""

                # 只对图片类型进行清洗
                if att_type.startswith("image/") and "data" in attachment:
                    result = sanitize_image(
                        image_data=attachment["data"],
                        mime_type=att_type,
                    )
                    # 用处理后的数据替换原始数据
                    processed = {**attachment, "data": result.image_data, "type": result.mime_type}
                    processed_attachments.append(processed)

                    if result.warning:
                        sanitize_warnings.append(result.warning)
                        logger.warning(f"[ImageSanitize] {result.warning}")
                else:
                    # 非图片附件直接保留
                    processed_attachments.append(attachment)

            # 更新消息的附件（如果 IncomingMessage 支持修改）
            if hasattr(message, "attachments"):
                message.attachments = processed_attachments

            # 把清洗警告附加到 raw 字段（后续构建 system prompt 时可注入）
            if sanitize_warnings and hasattr(message, "raw") and isinstance(message.raw, dict):
                message.raw["_image_warnings"] = sanitize_warnings

        # ── Upgrade34：入站消息去重检查 ─────────────────────────────────────────────
        # 提取去重所需的 4 个字段（使用 message 的属性）
        provider = channel_id                       # 渠道名作为 provider
        account_id = getattr(message, "bot_id", "") or ""  # Bot 账号 ID（可能为空）
        peer_id = message.user_id                   # 用户 ID 作为 peer_id
        message_id = getattr(message, "message_id", "") or ""  # 消息唯一 ID

        # 去重检查：重复消息直接丢弃，不触发 LLM
        if self.dedup.is_duplicate(provider, account_id, peer_id, message_id):
            return  # 静默丢弃，不继续处理

        # ── Upgrade35：入站消息防抖缓冲 ─────────────────────────────────────────────
        # 构造防抖消息字典（包含渠道消息所需的所有字段）
        debounce_msg = {
            "channel_id": channel_id,
            "user_id": message.user_id,
            "text": message.text,
            "peer_id": peer_id,  # 用于防抖分组
            "message_id": message_id,
        }
        # 推入防抖缓冲区，window_ms 内无新消息时才真正触发
        await self.debounce.push(debounce_msg)

    # -- 渠道管理方法（Step 15 旧模式，保留兼容）----------------------------------

    def register_channel(self, adapter: ChannelAdapter) -> None:
        """
        注册一个渠道适配器。

        注册时做两件事：
        1. 给 Adapter 设置消息处理器（当 Adapter 收到消息时，自动调用 Gateway 的处理逻辑）
        2. 把 Adapter 保存进 _channels 字典，按 channel_id 索引

        使用方式（在 main.py 或 test_channel.py 里）：
            terminal = TerminalAdapter()
            gateway.register_channel(terminal)
        """
        # 把 Gateway 自己的消息处理方法注入给 Adapter
        # 这样 Adapter 收到用户消息后，调用 _dispatch() 就会转发给这个 handler
        adapter.set_handler(self._handle_channel_message)

        # 把 Adapter 存进字典，以 channel_id 为 key
        self._channels[adapter.channel_id] = adapter

        print(f"[Gateway] 注册渠道: {adapter.channel_id}")

    async def start_channels(self) -> None:
        """
        启动所有已注册渠道（异步并行）。

        每个渠道的 start() 是一个长期运行的异步任务（如轮询循环），
        用 asyncio.create_task() 包装后并行运行，不会互相阻塞。

        注意：调用此方法后，任务在后台运行；
        如果只有一个渠道且想等它结束（如 TerminalAdapter），
        也可以直接 await adapter.start()，见 test_channel.py。
        """
        for channel_id, adapter in self._channels.items():
            # create_task 把协程包装成后台任务，立即返回，不等待 start() 结束
            asyncio.create_task(adapter.start())
            print(f"[Gateway] 启动渠道: {channel_id}")

    async def _handle_channel_message(self, incoming: IncomingMessage) -> OutgoingMessage:
        """
        处理来自任意渠道的入站消息（统一入口）。
        Step 62：新增群聊感知能力。

        这是所有渠道消息的汇聚点：
        - 根据 channel_id + user_id 生成或复用 session_id，保证同一用户的对话连续
        - Step 62：群聊模式下检测 @机器人，去掉 @ 前缀，注入群聊上下文
        - 调用 Gateway.send_message() 让 Agent 处理消息（含 WebSocket 实时推送）
        - 把 Agent 回复封装成 OutgoingMessage 返回给 Adapter

        参数：
            incoming — Adapter 构造的入站消息（包含用户文字、渠道 ID、用户 ID）

        返回：
            OutgoingMessage — 包含 Agent 回复文字，Adapter 用它发回给用户
        """
        # 用 channel_id:user_id 作为 session_id，保证同一用户在同一渠道的消息落到同一个 Session
        # 如果 Adapter 已经自带 session_id（例如 Telegram 的 chat_id），优先使用它
        session_id = incoming.session_id or f"{incoming.channel_id}:{incoming.user_id}"

        # ── Step 62：群聊感知处理 ─────────────────────────────────────────────────
        content = incoming.text                # 获取消息内容
        group_context = ""                     # 群聊上下文（默认为空）

        # 获取当前渠道的 Adapter（用于读取群聊配置）
        adapter = self._channels.get(incoming.channel_id)

        if adapter and getattr(adapter, "is_group_chat", lambda: False)():
            # 群聊模式：检查是否需要 @机器人
            if getattr(adapter, "require_mention", lambda: False)():
                bot_name = getattr(adapter, "get_bot_name", lambda: "助手")()
                # 导入群聊处理函数
                from core.group_chat import is_mention, strip_mention

                # 检查消息是否包含 @机器人
                if not is_mention(content, bot_name):
                    # 未被 @ → 静默忽略，仅记录日志
                    logger.debug(f"[群聊] 未被 @{bot_name}，忽略消息: {content[:30]!r}")
                    # 返回空回复（Adapter 不会发送任何消息）
                    return OutgoingMessage(
                        text="",
                        channel_id=incoming.channel_id,
                        user_id=incoming.user_id,
                        session_id=session_id
                    )

                # 被 @ → 去掉 @ 前缀
                content = strip_mention(content, bot_name)
                logger.debug(f"[群聊] 收到 @{bot_name} 消息，内容: {content[:50]!r}")

            # 构建群聊上下文（从 IncomingMessage 的 raw 字段提取最近消息历史）
            from core.group_chat import build_group_chat_context
            recent_messages = getattr(incoming, "recent_group_messages", [])
            if not recent_messages and incoming.raw:
                # 尝试从 raw 字段提取（格式由各 Adapter 定义）
                recent_messages = incoming.raw.get("recent_messages", []) if isinstance(incoming.raw, dict) else []
            group_context = build_group_chat_context(recent_messages)

        # 调用 Gateway 已有的 send_message 方法处理消息
        # send_message 内部会找到（或创建）Session，调用 Agent 执行循环，实时推送 WebSocket 事件
        reply_text = await self.send_message(
            session_id=session_id,
            user_input=content,              # 使用处理后的内容（去掉了 @ 前缀）
            source=incoming.channel_id,      # 标注消息来源渠道，方便日志和调试
            group_context=group_context      # Step 62：传入群聊上下文
        )

        # ── Step 66 新增：Human Delay（渠道消息发送前延迟）──────────────────────
        # 在返回 OutgoingMessage 之前应用延迟，让渠道侧（钉钉等）的回复也有自然延迟
        # send_typing 回调：如果 Adapter 实现了 send_typing 方法，延迟期间持续发送"正在输入"
        typing_fn = None
        if adapter and hasattr(adapter, "send_typing"):
            typing_fn = adapter.send_typing
        await apply_delay(reply_text, self._human_delay_cfg, send_typing=typing_fn)

        # 把 Agent 的文本回复封装成出站消息格式，返回给调用方（Adapter 的 _dispatch）
        return OutgoingMessage(
            text=reply_text,
            channel_id=incoming.channel_id,  # 发回原渠道
            user_id=incoming.user_id,         # 发给原用户
            session_id=session_id
        )

    # ─── Upgrade23 新增：消息队列相关方法 ──────────────────────────────────────

    async def handle_incoming_message(
        self,
        session_id: str,
        content: str,
        metadata: dict | None = None
    ) -> None:
        """
        Upgrade23 新增：统一消息入口，处理消息队列逻辑。
        Upgrade25 新增：触发 MESSAGE_RECEIVED、COMMAND_SLASH、MESSAGE_PREPROCESSED 事件。
        Upgrade34 新增：入站消息去重检查。
        根据 agent 运行状态决定直接处理或入队。
        """
        # ── Upgrade34：入站消息去重检查 ─────────────────────────────────────────────
        # 提取去重所需的 4 个字段
        provider    = (metadata or {}).get("channel_id", "unknown")  # 渠道名
        account_id  = (metadata or {}).get("bot_id", "")             # Bot 账号 ID
        peer_id     = (metadata or {}).get("user_id", "")            # 对话对象 ID
        message_id  = (metadata or {}).get("message_id", "")         # 消息唯一 ID
        
        # 去重检查：重复消息直接丢弃，不触发 LLM
        if self.dedup.is_duplicate(provider, account_id, peer_id, message_id):
            return  # 静默丢弃，不记录到任何 session

        # ── Upgrade25：触发 MESSAGE_RECEIVED（最早触发点）──────────────────────────
        # 构建 HookContext，填入消息相关信息
        msg_ctx = HookContext(
            event=HookEvent.MESSAGE_RECEIVED,
            session_id=session_id,
            message_content=content,  # hook 可修改此字段
            message_id=(metadata or {}).get("message_id"),
            channel_id=(metadata or {}).get("channel_id"),
            user_id=(metadata or {}).get("user_id"),
        )
        # 触发 hook，获取可能被修改的上下文
        msg_ctx = await hook_registry.emit(HookEvent.MESSAGE_RECEIVED, msg_ctx)

        # 检查是否被 hook 拦截
        if msg_ctx.cancelled:
            logger.info(f"[Gateway] 消息被 hook 拦截：session={session_id}")
            return  # 消息被拦截，不继续处理

        # 使用 hook 可能修改过的消息内容
        processed_content = msg_ctx.message_content or ""

        # ── Upgrade25：检测斜杠命令 ───────────────────────────────────────────────
        if processed_content.startswith("/"):
            # 解析命令名和参数：'/reset foo bar' → cmd_name='reset', cmd_args='foo bar'
            cmd_parts = processed_content[1:].split(" ", 1)  # 去掉 / 前缀后分割
            cmd_name = cmd_parts[0].strip() if cmd_parts else ""
            cmd_args = cmd_parts[1].strip() if len(cmd_parts) > 1 else ""

            # ── Upgrade27：/btw 旁路问答特殊处理 ────────────────────────────────────
            # /btw 命令不需要走 hook，直接处理，不传给 Agent 主循环
            if cmd_name.lower() == "btw":
                btw_question = cmd_args.strip()  # 截取 /btw 后面的侧问题内容
                if not btw_question:
                    # /btw 后面没有问题内容，给用户提示
                    await self._broadcast(session_id, {
                        "type": "btw_reply",
                        "content": "请在 /btw 后面输入你的侧问题，例如：/btw 这个格式是什么？"
                    })
                    return

                # 导入旁路问答模块（延迟导入，避免循环引用）
                from core.btw import run_btw_side_question
                session = await self.session_manager.get_or_create(session_id)
                try:
                    # 发起旁路 LLM 调用
                    # 传入 session.messages 作为背景上下文，传入 in_flight_prompt（如果有正在执行的主任务）
                    btw_answer = await run_btw_side_question(
                        session_messages=session.messages if session else [],
                        question=btw_question,
                        llm_client=self._agent.llm_client,
                        in_flight_prompt=getattr(session, "in_flight_prompt", None),
                    )
                    # 通过 WebSocket 推送旁路回答，type 标注为 btw_reply（区别于正常 assistant 消息）
                    # 注意：这里不追加到 session.messages，旁路回答对主任务透明
                    await self._broadcast(session_id, {
                        "type": "btw_reply",
                        "content": btw_answer
                    })
                except Exception as e:
                    logger.error(f"[btw] 旁路问答失败: {e}")
                    await self._broadcast(session_id, {
                        "type": "btw_reply",
                        "content": f"旁路回答失败：{e}"
                    })
                return  # 旁路调用完成后直接 return，不执行主任务流程
            # ── /btw 处理结束 ───────────────────────────────────────────────────────

            # 构建 COMMAND_SLASH 事件的 HookContext
            cmd_ctx = HookContext(
                event=HookEvent.COMMAND_SLASH,
                session_id=session_id,
                command_name=cmd_name,
                command_args=cmd_args,
                message_content=processed_content,
            )
            # 触发 hook
            cmd_ctx = await hook_registry.emit(HookEvent.COMMAND_SLASH, cmd_ctx)

            # 检查是否被 hook 处理（拦截）
            if cmd_ctx.cancelled:
                logger.info(f"[Gateway] 斜杠命令 /{cmd_name} 被 hook 处理，不传给 Agent")
                return  # 命令已被 hook 处理

        # ── Upgrade25：触发 MESSAGE_PREPROCESSED（进入 Agent 前）──────────────────
        pre_ctx = HookContext(
            event=HookEvent.MESSAGE_PREPROCESSED,
            session_id=session_id,
            message_content=processed_content,
            message_id=(metadata or {}).get("message_id"),
            channel_id=(metadata or {}).get("channel_id"),
            user_id=(metadata or {}).get("user_id"),
        )
        pre_ctx = await hook_registry.emit(HookEvent.MESSAGE_PREPROCESSED, pre_ctx)
        # 使用最终的消息内容（hook 可能再次修改）
        final_content = pre_ctx.message_content or ""

        # 获取或创建该会话的消息队列
        queue = queue_manager.get_or_create(session_id)
        # 获取会话实例
        session = await self.session_manager.get_or_create(session_id)
        # 判断 agent 是否正在运行
        agent_is_running = session.agent_running

        if not agent_is_running:
            # agent 空闲：直接处理，不走队列
            logger.info(f"[Queue] agent 空闲，直接处理消息: {final_content[:50]}...")
            await self._dispatch_to_agent(session_id, final_content, metadata)
            return

        # agent 运行中：判断入队策略
        strategy = self._determine_strategy(final_content, session, queue)

        # COLLECT 策略特殊处理：走防抖器
        if strategy == QueueStrategy.COLLECT:
            await self._collect_debouncer.add(
                session_id=session_id,
                content=content,
                flush_callback=self._on_collect_flush
            )
            # 通知前端消息已加入缓冲
            await self._notify_queued(session_id, strategy, queue.queue_size())
            return

        # 其他策略：构建消息并入队
        msg = queue_manager.build_message(
            session_id=session_id,
            content=final_content,
            strategy=strategy,
            metadata=metadata or {}
        )
        result = await queue.enqueue(msg)
        logger.info(f"[Queue] {result}")

        # INTERRUPT 策略：额外发送中断信号
        if strategy == QueueStrategy.INTERRUPT:
            session.request_interrupt()
            logger.info(f"[Queue] 中断请求已发送至 session {session_id}")

        # WebSocket 通知前端入队状态
        await self._notify_queued(session_id, strategy, queue.queue_size())

    def _determine_strategy(
        self,
        content: str,
        session,
        queue
    ) -> QueueStrategy:
        """
        根据消息内容判断入队策略。
        """
        content_lower = content.lower()

        # 中断关键词检测
        interrupt_keywords = ["等等", "停止", "取消", "stop", "cancel", "interrupt", "别做了"]
        if any(kw in content_lower for kw in interrupt_keywords):
            return QueueStrategy.INTERRUPT

        # 跟进关键词检测
        followup_keywords = ["完成后", "做完再", "等你做完", "after you finish"]
        if any(kw in content_lower for kw in followup_keywords):
            return QueueStrategy.FOLLOWUP

        # 如果 collect buffer 已有消息，继续走 collect 策略
        if queue.get_collect_buffer_size() > 0:
            return QueueStrategy.COLLECT

        # 默认转向策略
        return QueueStrategy.STEER

    async def _on_collect_flush(self, session_id: str, merged_content: str) -> None:
        """
        CollectDebouncer 防抖结束后回调：合并的消息入队。
        """
        queue = queue_manager.get_or_create(session_id)
        msg = queue_manager.build_message(
            session_id=session_id,
            content=merged_content,
            strategy=QueueStrategy.COLLECT,
            metadata={"merged_count": len(merged_content.split("\n"))}
        )
        result = await queue.enqueue(msg)
        logger.info(f"[Queue] Collect 合并后 {result}")

        # 通知前端消息已入队
        await self._notify_queued(session_id, QueueStrategy.COLLECT, queue.queue_size())

    async def _dispatch_to_agent(
        self,
        session_id: str,
        content: str,
        metadata: dict | None = None
    ) -> None:
        """
        直接派发消息给 Agent 处理（agent 空闲时调用）。
        """
        # 使用 _run_agent 方法处理消息
        asyncio.create_task(
            self._run_agent(session_id, content)
        )

    async def _notify_queued(
        self,
        session_id: str,
        strategy: QueueStrategy,
        queue_size: int
    ) -> None:
        """
        通过 WebSocket 通知前端消息入队状态。
        """
        messages = {
            QueueStrategy.FOLLOWUP: "消息已排队，agent 完成当前任务后继续处理",
            QueueStrategy.STEER: "消息将在下一个工具调用检查点生效",
            QueueStrategy.INTERRUPT: "已发送中断请求，agent 将在下一检查点停止",
            QueueStrategy.COLLECT: "消息已加入合并缓冲，等待防抖窗口结束",
        }

        event_data = {
            "type": "event",
            "event": "message.queued",
            "data": {
                "strategy": strategy.value,
                "queue_size": queue_size,
                "message": messages.get(strategy, "消息已入队"),
            }
        }

        await self._broadcast(session_id, event_data)


class CollectDebouncer:
    """
    Upgrade23 新增：消息防抖器。
    window_ms 内连续多条消息合并成一条处理。
    """

    def __init__(self, window_ms: int = 2000):
        self.window_ms = window_ms  # 防抖窗口（毫秒）
        self._pending: dict[str, list[str]] = {}   # session_id → 缓冲列表
        self._timers: dict[str, asyncio.Task] = {}  # session_id → 计时任务

    async def add(
        self,
        session_id: str,
        content: str,
        flush_callback
    ) -> None:
        """
        追加消息并重置计时器。
        """
        # 初始化该 session 的缓冲列表
        if session_id not in self._pending:
            self._pending[session_id] = []
        # 追加消息内容
        self._pending[session_id].append(content)

        # 取消旧计时器（如果存在）
        if session_id in self._timers:
            self._timers[session_id].cancel()
        # 创建新计时器任务
        self._timers[session_id] = asyncio.create_task(
            self._flush_after_delay(session_id, flush_callback)
        )

    async def _flush_after_delay(self, session_id: str, callback) -> None:
        """
        等待窗口期结束后合并 flush。
        """
        # 等待防抖窗口结束
        await asyncio.sleep(self.window_ms / 1000)
        # 取出该 session 的所有待处理消息
        messages = self._pending.pop(session_id, [])
        # 清理计时器引用
        self._timers.pop(session_id, None)

        if messages:
            # 用换行符合并多条消息
            merged = "\n".join(messages)
            # 调用回调函数处理合并后的消息
            await callback(session_id, merged)
