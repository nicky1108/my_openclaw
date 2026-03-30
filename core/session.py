"""
core/session.py — 会话类
Upgrade 03 修改：
  - 新增 to_full_dict()：把包含 messages 的完整状态序列化为 dict，供写盘使用
  - 新增 from_dict()（类方法）：从 dict 反序列化恢复 Session 实例，供启动时恢复使用
  - 原有 to_dict() 保留：只返回摘要信息，供列表展示使用
  - add_tool_result() 适配 Upgrade02 格式：新增 tool_call_id 参数
职责：管理一次对话的消息历史、元数据和超时状态
"""

import time                   # 标准库：获取当前时间戳
from typing import Optional   # 类型注解：Optional[str] 表示"字符串或 None"


class Session:
    """
    一次对话会话。

    Upgrade 03 变化：
    - 新增 to_full_dict()：包含 messages，用于 session_store.session_save()
    - 新增 from_dict()（类方法）：从磁盘数据恢复完整 Session，绕过 __init__ 直接赋值
    - add_tool_result() 新增 tool_call_id 参数，适配 Upgrade02 的标准 tool role 消息格式

    和 Step10 原版的关系：
    - 只增加了两个方法 + 一个参数，原有逻辑完全不变，对调用方影响极小
    """

    def __init__(self, session_id: str, system_prompt: str):
        """
        初始化一个新会话。

        参数：
            session_id:    会话唯一标识，由 SessionManager 生成传入
            system_prompt: 已注入最新记忆的完整 System Prompt
        """
        self.session_id = session_id          # 会话唯一 ID，全生命周期不变
        self.created_at = time.time()         # 创建时间（Unix 时间戳，浮点数）
        self.last_active_at = time.time()     # 最后活跃时间，每次追加消息时更新

        # 消息历史列表，格式与 LLM API 要求一致：[{"role": ..., "content": ...}]
        # 初始化时把 System Prompt 作为第一条消息插入
        self.messages: list[dict] = [
            {"role": "system", "content": system_prompt}
        ]

        # 会话元数据：存任意附加信息（如用户名、渠道类型、语言偏好等）
        self.metadata: dict = {}

        # Upgrade 23：Agent 运行状态字段
        self.agent_running: bool = False       # agent 当前是否在运行
        self.interrupt_requested: bool = False  # 是否有中断请求

        # Upgrade 27：/btw 旁路问答字段
        self.in_flight_prompt: Optional[str] = None  # 当前正在执行的主任务说明，/btw 旁路问答时使用

        # Upgrade 32：Fast Mode 快速响应开关
        self.fast_mode: Optional[bool] = None  # session 级 fast_mode 开关（None 表示未设置，遵循 config 配置）

        # Upgrade 38：会话话题标题
        # 首轮对话后自动生成，用于 Web UI 历史记录展示
        self.topic: Optional[str] = None

    # ── 消息追加方法 ────────────────────────────────────────────────────────

    def add_user_message(self, content: str) -> None:
        """追加一条用户消息到历史，并更新最后活跃时间"""
        self.last_active_at = time.time()  # 有新消息 = 有活跃，更新时间戳
        self.messages.append({"role": "user", "content": content})

    def add_assistant_message(self, content) -> None:
        """
        追加一条 Agent 回复到历史。

        Upgrade02 变化：支持传入 dict 格式消息（含 tool_calls 字段）。
        - 传入 str：构造 {"role": "assistant", "content": str}（兼容旧代码）
        - 传入 dict：直接追加（新的 function calling 格式，可能含 tool_calls 列表）
        """
        self.last_active_at = time.time()  # 更新活跃时间
        if isinstance(content, dict):
            # dict 格式：直接追加（含 tool_calls 等字段），供 LLM 下一轮识别工具调用上下文
            self.messages.append(content)
        else:
            # 字符串格式：兼容旧代码路径
            self.messages.append({
                "role": "assistant",
                "content": content,
            })

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        """
        追加工具执行结果到历史（Upgrade02 标准格式）。

        Upgrade02 起，工具结果消息必须包含 tool_call_id：
        → OpenAI 规定工具结果用 {"role": "tool", "tool_call_id": "...", "content": "..."}
        → tool_call_id 与 assistant 消息里的 tool_calls[i].id 对应
        → LLM 通过 tool_call_id 知道这条结果属于哪次工具调用
        """
        self.messages.append({
            "role": "tool",
            "tool_call_id": tool_call_id,  # 对应 assistant 消息里的 tool_calls[i].id
            "content": content,
        })

    def get_messages(self) -> list[dict]:
        """
        返回当前消息历史的副本（浅拷贝）。
        为什么返回副本？→ 防止外部代码直接修改 Session 内部列表，破坏状态一致性
        """
        return self.messages.copy()

    def get_message_count(self) -> int:
        """返回消息总条数（含 system 消息），供 list_sessions() 展示"""
        return len(self.messages)

    def is_expired(self, ttl_seconds: int = 3600) -> bool:
        """
        判断会话是否已超时。
        当前时间 - 最后活跃时间 > ttl_seconds → 超时
        默认 TTL 1 小时，超时的 Session 在服务启动时会被清理并删除磁盘文件
        """
        return (time.time() - self.last_active_at) > ttl_seconds

    # ── Upgrade 03 新增：序列化 / 反序列化 ────────────────────────────────

    def to_full_dict(self) -> dict:
        """
        把 Session 的完整状态序列化为 dict，用于写盘持久化。

        和 to_dict() 的核心区别：包含完整的 messages 列表。
        调用方：session_store.session_save(session.to_full_dict())
        """
        return {
            "session_id":     self.session_id,
            "created_at":     self.created_at,
            "last_active_at": self.last_active_at,
            "metadata":       self.metadata,
            "messages":       self.messages,   # 完整消息历史，to_dict() 里没有这个字段
            "fast_mode":      self.fast_mode,  # [Upgrade32] session 级 fast_mode 开关，None 表示未设置
            "topic":          self.topic,      # [Upgrade38] 会话话题标题，首轮对话后自动生成
            # Upgrade45C：保存 agent 运行状态字段
            "agent_running":      self.agent_running,
            "interrupt_requested": self.interrupt_requested,
            "in_flight_prompt":   self.in_flight_prompt,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Session":
        """
        从 dict 反序列化恢复 Session 实例（服务重启时由 SessionManager.initialize() 调用）。

        参数：
            data: session_store.session_load_all() 返回的单个 dict，
                  格式与 to_full_dict() 的返回值完全一致

        返回：
            包含完整历史 messages 的 Session 实例

        关键实现细节：
        - 用 object.__new__(cls) 创建空实例（跳过 __init__）
        - 为什么不调用 __init__？
          → __init__ 会把 system_prompt 重新插入 messages 列表，
            而我们要恢复的是磁盘上保存的原始 messages（已含 system 消息），不能重复插入
        - object.__new__ 是 Python 所有类的底层对象创建机制，
          pickle、dataclasses 等标准库在反序列化时也用类似机制
        """
        # 创建空实例，跳过 __init__（不执行任何初始化逻辑）
        instance = object.__new__(cls)

        # 手动逐字段赋值，完整恢复磁盘上保存的状态
        instance.session_id     = data["session_id"]
        instance.created_at     = data["created_at"]
        instance.last_active_at = data["last_active_at"]
        instance.metadata       = data.get("metadata", {})  # 兼容旧版没有 metadata 字段的文件
        instance.messages       = data["messages"]           # 恢复完整消息历史
        instance.fast_mode      = data.get("fast_mode")      # [Upgrade32] 恢复 fast_mode 开关（旧文件无此字段时为 None）
        instance.topic          = data.get("topic")          # [Upgrade38] 恢复话题标题（旧文件无此字段时为 None）
        # Upgrade45C 修复：恢复 agent_running 和 interrupt_requested 字段（旧文件无此字段时给默认值）
        instance.agent_running      = data.get("agent_running", False)
        instance.interrupt_requested = data.get("interrupt_requested", False)
        # Upgrade45C 修复：恢复 in_flight_prompt 字段（旧文件无此字段时为 None）
        instance.in_flight_prompt   = data.get("in_flight_prompt")

        return instance

    def to_dict(self) -> dict:
        """
        返回 Session 摘要信息（不含 messages），供 SessionManager.list_sessions() 展示。
        与 Step10 原版保持完全一致，外部调用代码无需修改。
        """
        return {
            "session_id":     self.session_id,
            "created_at":     self.created_at,
            "last_active_at": self.last_active_at,
            "message_count":  self.get_message_count(),
            "metadata":       self.metadata,
            "topic":          self.topic,  # [Upgrade38] 话题标题，供 Web UI 历史记录展示
        }

    # ── Upgrade 23 新增：运行状态管理 ───────────────────────────────────────

    def request_interrupt(self) -> None:
        """
        请求中断 agent 当前运行
        设置 interrupt_requested 标志位，agent 会在下一检查点响应
        """
        self.interrupt_requested = True  # 设置中断标志位