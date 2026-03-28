"""
server.py — HTTP + WebSocket Server（Agent 服务化）
Step 12：在 Step 11 的 HTTP Server 基础上：
  1. 引入 Gateway 消息路由层
  2. 添加 WebSocket 实时通信端点 /ws/{session_id}
  3. HTTP /chat 接口改走 Gateway（向前兼容，接口签名不变）
"""

import os                      # 获取环境变量（LLM API Key）

# 加载 .env 文件中的环境变量（必须在其他导入之前加载）
from dotenv import load_dotenv
load_dotenv()
import asyncio                 # Python 异步库，用于后台定时任务
from contextlib import asynccontextmanager  # FastAPI lifespan 生命周期管理

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
# FastAPI：核心应用类
# HTTPException：抛出 HTTP 错误（404、500 等）
# WebSocket：WebSocket 连接对象
# WebSocketDisconnect：客户端断开 WebSocket 时抛出的异常
from fastapi.staticfiles import StaticFiles    # 静态文件目录挂载
from fastapi.responses import JSONResponse, FileResponse  # 返回 JSON 响应、直接返回文件
from pydantic import BaseModel              # 定义请求/响应数据结构，自动校验
from typing import Optional                 # Optional[str] = 字符串或 None

# ── 导入项目内部模块 ─────────────────────────────────────────────────────
from core.tool_registry import ToolRegistry        # 工具注册表（Step 03）
from core.llm_client import LLMClient              # LLM 客户端（Step 04）
from core.tool_parser import ToolParser            # 工具调用解析器（Step 05）
from core.session_manager import SessionManager    # 会话管理器（Step 10）
from agent import Agent                            # Agent 核心执行循环（Step 06）
from gateway.gateway import Gateway                # Gateway 消息路由层（Step 12，新增）
from skills.skill_loader import SkillLoader   # Skill 插件加载器（Step 14 新增）

# ── 渠道加载（Step 16 新增）──────────────────────────────────────────────────
from channels.config import ChannelRegistry, load_channel_configs  # 注册中心 + YAML 加载函数
import channels.dingtalk  # noqa: F401  # 导入 dingtalk 模块，触发 @ChannelRegistry.register 装饰器，完成注册
# 说明：如果后续新增渠道（如 telegram.py），在这里追加 import channels.telegram 即可

# 引入所有工具 handler（与 main.py 保持一致）
from tools.echo import echo_handler
from tools.file_reader import read_file_handler
from tools.file_writer import write_file_handler
from tools.shell_runner import run_shell_handler
from tools.memory import memory_write_handler, memory_search_handler


# ── 配置常量 ─────────────────────────────────────────────────────────────

# 项目根目录（以 server.py 所在位置为基准，作为文件工具和 shell 工具的安全边界）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 定时清理超时会话的间隔（秒），600 = 10 分钟
CLEANUP_INTERVAL_SECONDS = 600


# ── 请求 / 响应数据模型（Pydantic）─────────────────────────────────────────
# Pydantic BaseModel 自动校验请求参数、生成 API 文档，无需手写校验代码

class ChatRequest(BaseModel):
    """POST /chat 的请求体"""
    message: str                        # 用户发送的消息内容，必填
    session_id: Optional[str] = None    # 指定会话 ID；不传则创建新会话


class ChatResponse(BaseModel):
    """POST /chat 的响应体"""
    session_id: str       # 本次对话所属的会话 ID（新建或已有）
    reply: str            # Agent 的最终文字回复
    message_count: int    # 本次回复后，该会话的消息总条数（含 system 消息）


class SessionInfo(BaseModel):
    """会话摘要信息（用于 GET /sessions 系列接口）"""
    session_id: str        # 会话唯一 ID
    created_at: float      # 创建时间（Unix 时间戳）
    last_active_at: float  # 最后活跃时间（Unix 时间戳）
    message_count: int     # 当前消息总条数


# ── 全局模块初始化 ──────────────────────────────────────────────────────────
# 这些对象在服务启动时创建一次，所有请求共享（避免每次请求重复初始化）

def _build_registry(skill_loader: Optional[SkillLoader] = None) -> ToolRegistry:
    """
    创建并注册所有工具，返回 ToolRegistry 实例。
    新增：接受 skill_loader 参数，把 Skill 插件的工具一并注册进来。
    """
    registry = ToolRegistry()
    # ── 内置工具注册（与之前版本一致）──────────────────────────────────────
    registry.register("echo", echo_handler, base_dir="")                       # echo 工具：无需 base_dir
    registry.register("read_file", read_file_handler, base_dir=BASE_DIR)       # 文件读取：受 base_dir 限制
    registry.register("write_file", write_file_handler, base_dir=BASE_DIR)     # 文件写入：受 base_dir 限制
    registry.register("run_shell", run_shell_handler, base_dir=BASE_DIR)       # Shell 执行：受 base_dir 限制
    registry.register("memory_write", memory_write_handler, base_dir="")       # 记忆写入：固定路径，无需 base_dir
    registry.register("memory_search", memory_search_handler, base_dir="")     # 记忆搜索：固定路径，无需 base_dir

    # ── Skill 插件工具注册（新增）──────────────────────────────────────────
    if skill_loader:
        for tool_name, handler in skill_loader.get_handlers().items():
            # Skill 工具不需要 base_dir 限制（Skill 自己管理安全边界）
            registry.register(tool_name, handler, base_dir="")
            print(f"[server] 注册 Skill 工具: {tool_name}")

    return registry


def _build_base_system_prompt() -> str:
    """
    返回基础 System Prompt。
    Step 14 新增：末尾追加所有已加载 Skill 的使用说明，
    让 LLM 知道有哪些 Skill 工具可用以及何时使用它们。
    """
    base = """你是一个智能助手，可以使用以下工具帮助用户完成任务。

调用工具时，使用以下 XML 格式：
<function_calls>
<invoke name="工具名">
<parameter name="参数名">参数值</parameter>
</invoke>
</function_calls>

可用工具：

1. echo
   描述：将输入原样返回，用于测试
   参数：message（字符串）

2. read_file
   描述：读取项目内的文件内容
   参数：path（文件路径）

3. write_file
   描述：向文件写入内容（覆盖写）
   参数：path（文件路径），content（要写入的内容）

4. run_shell
   描述：执行 shell 命令（仅限白名单命令）
   参数：command（命令字符串），cwd（工作目录，可选）

5. memory_write
   描述：把重要信息写入长期记忆，下次对话时还能找到。
   参数：content（要记录的内容，必填），category（分类，可选：user_preference / project_info / decision / general）

6. memory_search
   描述：在长期记忆中搜索相关信息，用关键词匹配。
   参数：query（搜索关键词，必填），limit（最多返回几条，可选，默认 5）

注意：只在需要使用工具时才调用，不要重复调用相同的工具和参数。"""

    # ── 注入 Skill 上下文（Step 14 新增）──────────────────────────────────
    # 把所有已加载 Skill 的使用说明追加到 System Prompt 末尾
    # 这样 LLM 在对话时能看到 Skill 工具的存在，并知道何时使用它们
    skill_context = _skill_loader.get_system_context()  # 从已初始化的全局 _skill_loader 获取
    if skill_context:
        base += "\n\n" + skill_context  # 追加 Skill 上下文，与基础 prompt 用空行分隔

    return base


# ── Skill 插件加载（新增，Step 14）────────────────────────────────────────────
# 在初始化其他模块之前先加载 Skill，这样 _build_registry 才能拿到 Skill 工具
_skill_loader = SkillLoader(skills_dir="skills")   # 指向项目根目录下的 skills/ 目录
_skill_loader.scan_and_load()                       # 扫描并加载所有合法 Skill

# ── 创建全局共享的模块实例 ────────────────────────────────────────────────────
# 把 skill_loader 传给 _build_registry，确保 Skill 工具被注册进去
_registry = _build_registry(skill_loader=_skill_loader)
_llm_client = LLMClient()    # 从环境变量读取 LLM API Key
_tool_parser = ToolParser()  # 工具调用解析器，无状态，可全局共享

# Agent 实例：无状态，多请求共享没有问题（每次 run() 接收独立的 messages 参数）
agent = Agent(
    registry=_registry,
    llm_client=_llm_client,
    tool_parser=_tool_parser,
)

# SessionManager 实例：持有所有会话状态，全局只有一个
session_manager = SessionManager(
    base_system_prompt=_build_base_system_prompt(),
    session_ttl=3600,   # 会话超时时间：1 小时（3600 秒）
)

# Gateway 实例：消息路由层，持有 session_manager 和 agent 引用
# 为什么 Gateway 需要 agent？→ Gateway 的 send_message() 方法需要调用 agent.run()
gateway = Gateway(
    session_manager=session_manager,
    agent=agent,
)


# ── 生命周期管理（服务启动 / 关闭钩子）───────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan 生命周期管理器。
    yield 之前：服务启动时执行（开启后台定时清理任务）。
    yield 之后：服务关闭时执行（取消后台任务、释放资源）。
    """
    # 启动后台定时清理任务（每 10 分钟清理一次超时会话）
    # asyncio.create_task() 让 periodic_cleanup() 在后台独立运行，不阻塞主流程
    cleanup_task = asyncio.create_task(periodic_cleanup())
    print("[Server] 启动完成，监听端口 8000...")
    print("[Server] HTTP API 文档：http://localhost:8000/docs")
    print("[Server] WebSocket 端点：ws://localhost:8000/ws/{session_id}")

    # ── 从 channels.yaml 加载并注册渠道（Step 16 新增）────────────────────────
    channel_configs = load_channel_configs("channels.yaml")  # 读取 YAML，得到启用的配置列表

    for cfg in channel_configs:
        try:
            # 按配置里的 type 从注册中心找 Adapter 类，调用 from_config() 实例化
            adapter = ChannelRegistry.create_from_config(cfg)
            gateway.register_channel(adapter)   # 注册到 Gateway
            print(f"[server] 渠道已注册: {cfg.display_name} (type={cfg.type})")
        except Exception as e:
            # 单个渠道加载失败不影响其他渠道和 Web UI 的正常启动
            print(f"[server] 渠道加载失败: {cfg.display_name} — {e}")

    if channel_configs:
        await gateway.start_channels()   # 启动所有已注册渠道（异步后台任务）
        print(f"[server] 共启动 {len(channel_configs)} 个渠道")
    else:
        print("[server] channels.yaml 中没有启用的渠道，跳过渠道启动")

    yield  # 服务正常运行中（所有请求在这里处理）

    # 服务关闭：取消后台定时任务，避免产生"Task was destroyed but it is pending"警告
    cleanup_task.cancel()
    try:
        await cleanup_task  # 等待任务真正结束
    except asyncio.CancelledError:
        pass  # CancelledError 是正常取消信号，直接忽略
    print("[Server] 已关闭。")


async def periodic_cleanup():
    """
    后台协程：每隔 CLEANUP_INTERVAL_SECONDS 秒自动清理超时会话。
    用 asyncio.sleep() 而不是 time.sleep()：
    → asyncio.sleep() 是非阻塞的，让出控制权给事件循环，不影响其他请求处理
    → time.sleep() 是阻塞的，整个进程会卡住，不能用在异步代码里
    """
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)  # 非阻塞等待 10 分钟
        count = session_manager.cleanup_expired()       # 清理超时会话，返回清理数量
        if count > 0:
            print(f"[Server] 定时清理：共清理 {count} 个超时会话，"
                  f"剩余 {session_manager.session_count()} 个")


# ── FastAPI 应用实例 ──────────────────────────────────────────────────────────

app = FastAPI(
    title="My OpenClaw",                     # API 文档标题
    description="Personal AI Agent Service", # API 文档描述
    version="0.14.0",                        # 版本号（对应 Step 14：Skill 插件系统）
    lifespan=lifespan,                       # 绑定 lifespan 生命周期管理器
)

# ── 静态文件服务 ──────────────────────────────────────────────────────────
# 把 ./static 目录挂载到 /static 路径，浏览器可直接访问 /static/xxx.css 等
# 注意：mount 必须在所有 @app.get/@app.post 路由定义之前或之后都可以，
#       但不能与同前缀的路由冲突
app.mount("/static", StaticFiles(directory="static"), name="static")

# ── Web UI 根路由 ────────────────────────────────────────────────────────
@app.get("/")
async def serve_ui():
    """
    访问根路径 / 时返回 Web UI 页面。
    FileResponse 直接把 static/index.html 作为 HTTP 响应体返回，
    浏览器会自动解析并渲染为 HTML 页面。
    """
    return FileResponse("static/index.html")


# ── HTTP 端点（Routes）────────────────────────────────────────────────────────

@app.get("/health")
async def health_check():
    """
    健康检查接口。
    返回服务状态 + 当前活跃会话数 + 版本号。
    监控系统定期调用此接口，确认服务是否正常运行。
    """
    return {
        "status": "healthy",                                   # 服务正常标识
        "active_sessions": session_manager.session_count(),   # 当前活跃会话数
        "version": "0.14.0",                                   # 服务版本号
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    核心对话接口（HTTP 版本）。
    Step 12 改动：统一走 Gateway 处理，
    WebSocket 订阅者可以同时收到 HTTP 请求触发的状态推送。

    - 不传 session_id → 自动创建新会话（返回新 session_id，客户端保存后用于后续请求）
    - 传 session_id → 使用已有会话（保留对话历史，实现多轮对话）
    - 传的 session_id 不存在 → 自动创建该 ID 的新会话
    """
    # 决定 session_id：有则用，没有则创建新会话并取其 ID
    if request.session_id:
        # 指定了 session_id，get_or_create 确保会话存在
        session_id = request.session_id
    else:
        # 没有指定，创建新会话，取新会话的 ID
        new_session = session_manager.create_session()
        session_id = new_session.session_id

    # 通过 Gateway 处理消息（Gateway 负责调用 Agent + 推送状态给 WebSocket 订阅者）
    # 为什么不直接调用 agent.run()？
    # → 改走 Gateway 后，HTTP 请求处理的状态也会推送给订阅该 session 的 WebSocket 客户端
    #   比如：同一个 session 的 WebSocket 客户端能实时看到 HTTP 请求触发的 Agent 处理过程
    reply = await gateway.send_message(
        session_id=session_id,
        user_input=request.message,
        source="http",   # 标记消息来源为 HTTP
    )

    # 取 Session 对象，用于获取消息条数
    session = session_manager.get_session(session_id)
    message_count = session.get_message_count() if session else 0

    return ChatResponse(
        session_id=session_id,
        reply=reply,
        message_count=message_count,
    )


@app.get("/sessions", response_model=list[SessionInfo])
async def list_sessions():
    """列出所有活跃会话的摘要信息"""
    sessions = session_manager.list_sessions()  # 返回 list[dict]
    return sessions  # Pydantic 自动把每个 dict 转成 SessionInfo


@app.get("/sessions/{session_id}", response_model=SessionInfo)
async def get_session(session_id: str):
    """获取指定会话的摘要信息，会话不存在时返回 404"""
    session = session_manager.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"会话 '{session_id}' 不存在")
    return session.to_dict()


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """删除指定会话，会话不存在时返回 404"""
    session = session_manager.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"会话 '{session_id}' 不存在")
    # 直接从 SessionManager 内部字典中删除（Step 10 未封装 delete 方法）
    del session_manager._sessions[session_id]
    return {"message": f"会话 '{session_id}' 已删除"}


@app.get("/sessions/{session_id}/history")
async def get_history(session_id: str):
    """获取指定会话的完整消息历史，会话不存在时返回 404"""
    session = session_manager.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"会话 '{session_id}' 不存在")
    history = session.get_messages()  # 返回消息历史的浅拷贝
    return {
        "session_id": session_id,
        "message_count": len(history),
        "history": history,
    }


# ── WebSocket 端点 ────────────────────────────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """
    WebSocket 实时通信端点。
    连接地址：ws://localhost:8000/ws/{session_id}

    客户端连接后，可以：
    1. 发送消息给 Agent（JSON 格式）
    2. 实时接收 Agent 的处理状态和最终回复（服务端主动推送）

    客户端发送格式（JSON）：
      {"type": "chat", "message": "用户的问题"}   → 发送消息给 Agent
      {"type": "ping"}                            → 心跳检测

    服务端推送格式（JSON）：
      {"type": "connected", "session_id": "...", "message": "连接成功！..."}   → 连接建立时
      {"type": "status", "status": "processing", "message": "..."}            → 处理中
      {"type": "reply", "content": "Agent 的回复", "session_id": "..."}        → 最终回复
      {"type": "error", "message": "错误信息"}                                 → 出错了
      {"type": "pong"}                                                         → 心跳响应
    """
    # 接受 WebSocket 连接（完成 HTTP Upgrade 握手，正式建立 WebSocket 连接）
    await websocket.accept()

    # 注册到 Gateway：订阅这个 session 的消息推送
    # 之后只要这个 session 有消息（无论来自 WebSocket 还是 HTTP），都会推送到这个连接
    await gateway.subscribe(session_id, websocket)

    # 发送欢迎消息（告知客户端连接成功，可以开始发消息了）
    await websocket.send_json({
        "type": "connected",       # 消息类型：连接成功
        "session_id": session_id,  # 回传当前的 session_id
        "message": "连接成功！发送 {\"type\": \"chat\", \"message\": \"你好\"} 开始对话。",
    })

    try:
        # 进入消息接收循环：持续等待并处理客户端发来的消息
        # 为什么用 while True？→ WebSocket 是长连接，需要持续监听，直到连接断开
        while True:
            # 等待客户端发送 JSON 格式的消息（阻塞，直到有新消息或连接断开）
            data = await websocket.receive_json()

            if data.get("type") == "chat":
                # 客户端发来了聊天消息
                user_input = data.get("message", "").strip()  # 取消息内容，去掉前后空白

                if not user_input:
                    # 消息为空，返回错误提示，继续等待下一条消息
                    await websocket.send_json({
                        "type": "error",
                        "message": "消息不能为空，请发送有效内容",
                    })
                    continue  # 跳回 while True 等待下一条消息

                # 通过 Gateway 处理消息
                # Gateway 内部会：
                #   1. 广播 status=processing（触发 _broadcast，这个连接也会收到）
                #   2. 调用 agent.run() 处理消息
                #   3. 广播 type=reply（这个连接也会收到最终回复）
                # 因此这里不需要再手动 send_json，Gateway 的 _broadcast 会负责推送
                await gateway.send_message(
                    session_id=session_id,
                    user_input=user_input,
                    source="websocket",  # 标记来源为 WebSocket
                )

            elif data.get("type") == "ping":
                # 心跳检测：客户端定期发 ping，服务端回 pong
                # 用途：保持连接活跃（防止中间代理/防火墙因长时间无数据而断开连接）
                await websocket.send_json({"type": "pong"})

            else:
                # 收到未知类型的消息，返回提示（不中断连接）
                await websocket.send_json({
                    "type": "error",
                    "message": f"未知消息类型: {data.get('type')}，支持 'chat' 和 'ping'",
                })

    except WebSocketDisconnect:
        # 客户端主动断开连接（关闭浏览器、网络中断等），这是正常情况，不需要报错
        print(f"[WebSocket] 客户端断开连接，session_id: {session_id}")

    finally:
        # 无论是正常断开还是异常退出，都要从 Gateway 取消订阅，清理资源
        # 为什么放在 finally？→ 确保无论怎么退出（正常/异常），订阅都能被清理
        await gateway.unsubscribe(session_id, websocket)


# ── Skill 管理接口（Step 14 新增）────────────────────────────────────────────

@app.get("/skills")
async def list_skills():
    """
    GET /skills — 列出所有已加载的 Skill 及其工具数量。
    用途：查看当前系统加载了哪些 Skill 插件。
    """
    return {
        "skills": _skill_loader.list_skills(),   # 调用 SkillLoader 的 list_skills() 方法
        "total": len(_skill_loader.list_skills()),
    }


@app.post("/admin/reload-skills")
async def reload_skills():
    """
    POST /admin/reload-skills — 热加载新增的 Skill。
    使用场景：往 skills/ 目录里放了新 Skill 后，无需重启服务，直接调用此接口触发加载。
    注意：此接口只加载新增的 Skill，不会卸载已有的 Skill（防止中断正在进行的对话）。
    生产环境建议加权限验证（如 API Key 或 Basic Auth）。
    """
    new_skills = _skill_loader.reload()   # 调用热加载，返回新加载的 Skill 名称列表

    if new_skills:
        # 把新 Skill 的工具注册到 _registry（全局共享，立即生效）
        for tool_name, handler in _skill_loader.get_handlers().items():
            if tool_name not in _registry._tools:   # 只注册未注册过的工具，防止覆盖内置工具
                _registry.register(tool_name, handler, base_dir="")
                print(f"[server] 热加载注册工具: {tool_name}")

        return {
            "message": f"成功热加载 {len(new_skills)} 个新 Skill",
            "new_skills": new_skills,
        }
    else:
        return {"message": "没有发现新 Skill，当前所有 Skill 已是最新", "new_skills": []}


# ── 启动入口 ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "server:app",    # 格式：<模块名>:<FastAPI 实例变量名>
        host="0.0.0.0",  # 监听所有网络接口（包括本地回环和局域网）
        port=8000,        # 服务端口
        reload=True,      # 开发模式：代码修改后自动重启（生产环境应去掉）
    )
