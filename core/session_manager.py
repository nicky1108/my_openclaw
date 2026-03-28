"""
core/session_manager.py — 会话管理器
职责：统一管理所有 Session 的创建、查找、清理
设计原则：Session 的「注册处」，调用方通过 session_id 来索引具体的 Session
"""

import uuid   # Python 标准库：生成全局唯一 ID（UUID4 随机生成，碰撞概率极低）
from typing import Optional  # Optional 表示返回值可能是 None

from core.session import Session              # Session 类定义
from core.memory_store import memory_load_recent  # 读取最近记忆，注入到 System Prompt


# 注入 System Prompt 的最近记忆条数（保持和 Step09 agent.py 里的常量一致）
MEMORY_INJECT_LIMIT = 10


class SessionManager:
    """
    会话管理器。

    核心职责：
    1. 创建新会话（自动生成 session_id，注入最新记忆到 System Prompt）
    2. 通过 session_id 查找已有会话
    3. 列出所有活跃会话
    4. 清理超时会话（释放内存）

    和 Session 的关系：
    - SessionManager 是「登记册」，知道所有会话的存在
    - Session 是「房间」，只负责自己内部的状态
    - 调用方（main.py 或 Gateway）先问 SessionManager 要 Session，再和 Session 交互
    """

    def __init__(self, base_system_prompt: str, session_ttl: int = 3600):
        """
        初始化 SessionManager。

        参数：
            base_system_prompt: 基础 System Prompt 模板（不含记忆内容）
                                创建新 Session 时，会把最新记忆动态注入后传入
            session_ttl:        会话超时时间（秒），默认 1 小时
        """
        # 所有活跃会话的字典：key = session_id，value = Session 实例
        self._sessions: dict[str, Session] = {}

        # 保存基础 System Prompt，每次创建新 Session 时用它注入记忆
        self._base_system_prompt = base_system_prompt

        # 会话超时阈值
        self._session_ttl = session_ttl

    def _build_system_prompt(self) -> str:
        """
        把基础 System Prompt 和当前最新记忆拼接，生成完整 System Prompt。

        为什么每次创建新 Session 时都要重新构建？
        → 新 Session 代表一次新的对话开始，此时应注入最新的记忆内容
        → 如果两次会话之间用户新增了记忆，新 Session 应该能看到

        不在 Session 存续期间重建的原因：
        → System Prompt 是对话开头那条 system 消息，LLM 已经看过了
        → 中途修改 system 消息会破坏对话连贯性
        → 记忆更新的效果在「下一次新会话」时生效，这是合理的行为
        """
        recent_memories = memory_load_recent(limit=MEMORY_INJECT_LIMIT)

        # 没有任何记忆，直接返回基础 System Prompt
        if not recent_memories:
            return self._base_system_prompt

        # 把每条记忆格式化为 "- [分类] 内容" 的列表项
        memory_lines = [
            f"- [{item['category']}] {item['content']}"
            for item in recent_memories
        ]
        memory_block = "\n".join(memory_lines)

        # 拼接基础 Prompt + 记忆块，用两个换行分隔保证视觉清晰
        return (
            f"{self._base_system_prompt}\n\n"
            f"## 已知背景信息（来自长期记忆）\n"
            f"{memory_block}"
        )

    def create_session(self, session_id: Optional[str] = None) -> Session:
        """
        创建一个新会话。

        参数：
            session_id: 可选，指定 session_id；不传则自动生成 UUID 前 8 位
                        Step 12 Gateway 会用固定 session_id（来自客户端连接标识）
                        命令行交互时不传，自动生成即可

        返回：
            新创建的 Session 实例（同时注册到内部字典）
        """
        if session_id is None:
            # uuid4() 生成随机 UUID，取前 8 位做 session_id
            # 8 位十六进制有 16^8 ≈ 42 亿种组合，日常使用碰撞概率极低
            session_id = str(uuid.uuid4())[:8]

        # 注入最新记忆，构建完整 System Prompt
        system_prompt = self._build_system_prompt()

        # 创建 Session 实例
        session = Session(session_id=session_id, system_prompt=system_prompt)

        # 注册到字典（如果 session_id 已存在，覆盖旧会话）
        self._sessions[session_id] = session

        print(f"[SessionManager] 新建会话: {session_id}")
        return session

    def get_session(self, session_id: str) -> Optional[Session]:
        """
        通过 session_id 查找已有会话，不存在时返回 None。

        调用方收到 None 时，应自行决定是报错还是创建新会话。
        Step 12 Gateway 会用这个方法路由消息。
        """
        return self._sessions.get(session_id)  # dict.get() 不存在时返回 None，不抛异常

    def get_or_create(self, session_id: str) -> Session:
        """
        查找已有会话；不存在则创建新会话。

        这是最常用的方法：
        - 第一次收到某用户的消息 → 创建新会话
        - 后续消息 → 直接返回已有会话（保留完整历史）

        参数：
            session_id: 要查找或创建的会话 ID
        """
        existing = self.get_session(session_id)
        if existing is not None:
            return existing  # 找到了，直接返回，保留历史
        return self.create_session(session_id=session_id)  # 没找到，创建新的

    def list_sessions(self) -> list[dict]:
        """
        返回所有活跃会话的摘要列表（每项是 Session.to_dict() 的结果）。
        Step 12 的 Gateway 可以通过这个接口展示当前在线会话。
        """
        return [s.to_dict() for s in self._sessions.values()]

    def cleanup_expired(self) -> int:
        """
        清理所有超时会话，释放内存。

        返回：
            本次清理的会话数量

        调用时机：
        - Step 11 HTTP Server 启动后，会设置定时任务定期调用
        - 目前（Step 10）在命令行模式下不会自动触发，需要手动调用
        """
        # 找出所有超时的 session_id
        expired_ids = [
            sid for sid, session in self._sessions.items()
            if session.is_expired(self._session_ttl)
        ]

        # 逐个删除
        for sid in expired_ids:
            del self._sessions[sid]
            print(f"[SessionManager] 清理超时会话: {sid}")

        if expired_ids:
            print(f"[SessionManager] 共清理 {len(expired_ids)} 个会话，剩余 {len(self._sessions)} 个")

        return len(expired_ids)  # 返回清理数量，方便调用方记录日志

    def session_count(self) -> int:
        """返回当前活跃会话总数"""
        return len(self._sessions)
