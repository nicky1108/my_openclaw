"""
gateway/protocol.py — WebSocket RPC 帧结构定义
职责：
  定义三种帧类型的结构和序列化方法，统一前后端的通信协议。

三种帧类型：
  req   (Request)  — 客户端 → 服务端，主动发起请求，必须携带唯一 id
  res   (Response) — 服务端 → 客户端，回应某个 req，携带相同 id
  event (Event)    — 服务端 → 客户端，服务端主动推送，不需要客户端先发请求

设计来源：参考 OpenClaw 的 ipc-schema.ts，标准 JSON-RPC 2.0 风格简化版。

为什么要有 id 字段？
  WebSocket 是全双工的，服务端和客户端可以同时发消息，没有"等待顺序"的保证。
  如果没有 id，收到一条 res 时，你不知道它对应哪个 req（尤其是同时有多个命令在等审批）。
  有了 id，req 和对应的 res 可以一一匹配，前端可以精确地把"某个弹窗"关掉。

method 字段的作用：
  把路由逻辑从代码逻辑里解耦出来，Gateway 只需要 if method == "xxx" 就能分发，
  而不是靠约定某个字段存在或不存在来猜意图。
"""

import json  # Python 标准库：用于 JSON 序列化和反序列化
import uuid  # Python 标准库：用于生成 UUID4 唯一标识符
from dataclasses import dataclass, field  # dataclass 简化类定义，自动生成 __init__ 等方法
from typing import Any  # Any 类型，表示任意类型


# ── 帧类型常量 ──────────────────────────────────────────────────────────────

class FrameType:
    """WebSocket 帧类型枚举（用类常量代替 Enum，避免序列化时多一层 .value）"""
    REQ   = "req"    # 客户端发起请求
    RES   = "res"    # 服务端响应请求
    EVENT = "event"  # 服务端主动推送事件


# ── method 名称常量 ──────────────────────────────────────────────────────────

class Method:
    """所有已知的 method 名称，集中定义防止拼写错误"""
    # 客户端发往服务端的 req method
    CHAT_SEND         = "chat.send"          # 发送聊天消息
    SESSION_LIST      = "session.list"       # 列出所有 Session
    SESSION_CREATE    = "session.create"     # 新建 Session
    SYSTEM_ABORT      = "system.abort"       # 终止当前 Agent 执行
    APPROVAL_RESPOND  = "approval.respond"   # 响应命令审批请求

    # 服务端推给客户端的 event type（event 帧的 event_type 字段）
    AGENT_THINKING    = "agent.thinking"     # Agent 正在思考（流式输出片段）
    AGENT_REPLY       = "agent.reply"        # Agent 最终回复（完整内容）
    AGENT_TOOL_CALL   = "agent.tool_call"    # Agent 调用了某个工具
    AGENT_TOOL_RESULT = "agent.tool_result"  # 工具执行结果
    APPROVAL_REQUEST  = "approval.request"   # 命令需要用户审批（弹窗）
    LOOP_WARNING      = "loop.warning"       # 循环检测告警
    SESSION_UPDATED   = "session.updated"    # Session 状态变更通知


@dataclass
class ReqFrame:
    """
    客户端 → 服务端 的请求帧。
    - id：唯一请求 ID（UUID4），用于把对应的 res 和这个 req 匹配上
    - method：请求的操作名，如 "chat.send"、"approval.respond"
    - params：请求参数（任意 dict），由具体 method 决定结构
    """
    method: str  # 请求的操作名称，如 "chat.send"
    params: dict = field(default_factory=dict)   # 默认空 dict，避免可变默认值陷阱
    id: str = field(default_factory=lambda: str(uuid.uuid4()))  # 自动生成唯一 ID

    @classmethod
    def from_dict(cls, data: dict) -> "ReqFrame":
        """从收到的 JSON dict 构造 ReqFrame（服务端解析客户端消息用）"""
        return cls(
            method=data.get("method", ""),        # 取 method 字段，不存在则为空字符串
            params=data.get("params", {}),         # 取 params 字段，不存在则为空 dict
            id=data.get("id", str(uuid.uuid4())), # 取 id，客户端没传则服务端自动生成
        )


@dataclass
class ResFrame:
    """
    服务端 → 客户端 的响应帧，对应某个 ReqFrame。
    - id：与对应 req 相同的 ID（让前端知道这是哪个请求的结果）
    - ok：True 表示成功，False 表示失败
    - data：成功时的返回数据
    - error：失败时的错误信息（ok=False 时有值）
    """
    id: str                          # 必须与对应 req 的 id 相同
    ok: bool = True                  # True 成功，False 失败
    data: Any = None                 # 成功时的返回数据（任意类型）
    error: str | None = None         # 失败时的错误描述

    def to_dict(self) -> dict:
        """序列化为 dict，准备 json.dumps 发送"""
        return {
            "type": FrameType.RES,   # 帧类型标记
            "id": self.id,           # 与 req 对应的 id
            "ok": self.ok,           # 是否成功
            "data": self.data,       # 返回数据
            "error": self.error,     # 错误信息（成功时为 None）
        }

    def to_json(self) -> str:
        """序列化为 JSON 字符串（WebSocket 发送用）"""
        return json.dumps(self.to_dict(), ensure_ascii=False)  # ensure_ascii=False 支持中文


@dataclass
class EventFrame:
    """
    服务端 → 客户端 的事件推送帧（不需要客户端先发请求）。
    - event_type：事件类型，如 "agent.thinking"、"approval.request"
    - data：事件携带的数据
    - session_id：事件归属的 Session（前端用于路由到对应聊天窗口）
    """
    event_type: str                  # 事件类型，见 Method.AGENT_* / Method.APPROVAL_* 等
    data: Any = None                 # 事件数据，由具体 event_type 决定结构
    session_id: str | None = None    # 归属 Session，None 表示广播给所有连接

    def to_dict(self) -> dict:
        """序列化为 dict"""
        return {
            "type": FrameType.EVENT,          # 帧类型标记
            "event_type": self.event_type,    # 事件类型
            "data": self.data,                # 事件数据
            "session_id": self.session_id,    # 归属 Session
        }

    def to_json(self) -> str:
        """序列化为 JSON 字符串（WebSocket 发送用）"""
        return json.dumps(self.to_dict(), ensure_ascii=False)


def parse_frame(raw: str) -> ReqFrame | None:
    """
    把收到的原始 JSON 字符串解析为 ReqFrame。
    - 解析失败（非 JSON / 缺少 method 字段）返回 None
    - 调用方收到 None 时应回一个 ResFrame(ok=False, error="invalid frame")
    """
    try:
        data = json.loads(raw)  # 解析 JSON 字符串为 dict
    except json.JSONDecodeError:
        return None             # 不是合法 JSON，返回 None

    if not isinstance(data, dict):
        return None             # JSON 是数组或其他类型，返回 None

    if "method" not in data:
        return None             # 缺少 method 字段，无法路由，返回 None

    return ReqFrame.from_dict(data)  # 构造 ReqFrame 并返回
