"""
core/session_manager.py — 会话管理器
Upgrade 03 修改：
  - 新增 initialize()：服务启动时从磁盘恢复所有历史 Session
  - 新增 flush_session()：Session 变更后立即写盘（Write-Through 策略）
  - create_session() 改为 async（内部调用了 async 的 flush_session）
  - get_or_create() 改为 async（内部调用了 async 的 create_session）
  - cleanup_expired() 改为 async（内部调用了 async 的 session_delete）
"""

import uuid                   # 标准库：生成全局唯一 ID
from typing import Optional   # 类型注解：Optional 表示返回值可能是 None

from core.session import Session                    # Session 类
from core.memory_store import memory_load_recent    # 读取最近记忆，注入 System Prompt
from core.session_store import (                    # Upgrade03 新增：存储层函数
    session_save,
    session_load_all,
    session_delete,
)

# 注入 System Prompt 的最近记忆条数（与 Step10 保持一致）
MEMORY_INJECT_LIMIT = 10

# Upgrade04 新增：相关性注入的 token 预算（注入的记忆总 token 不超过这个数）
# 防止记忆条目太多时 System Prompt 超出 token 上限
MEMORY_TOKEN_BUDGET = 2000


class SessionManager:
    """
    会话管理器。

    Upgrade03 新增能力：
    1. initialize()：服务启动时从磁盘一次性加载所有历史 Session
    2. flush_session()：Write-Through 写盘，每条消息追加后立即持久化
    3. cleanup_expired() 同时清理内存和磁盘文件

    其余方法（list_sessions / session_count）与 Step10 保持不变，外部代码无需修改。
    """

    def __init__(self, base_system_prompt: str, session_ttl: int = 3600):
        """
        初始化 SessionManager。

        参数：
            base_system_prompt: 基础 System Prompt（不含记忆内容）
                                创建新 Session 时，会动态注入最新记忆后传入
            session_ttl:        会话超时时间（秒），默认 1 小时
        """
        self._sessions: dict[str, Session] = {}        # 内存中的活跃会话字典
        self._base_system_prompt = base_system_prompt  # 基础 System Prompt 模板
        self._session_ttl = session_ttl                # 超时阈值

    async def initialize(self) -> None:
        """
        从磁盘加载所有历史 Session，恢复到内存。
        应在服务启动时调用一次（在 FastAPI 的 startup 事件或 lifespan 里 await 调用）。

        加载逻辑：
        1. 读取 .openclaw-sessions/ 下所有 JSON 文件
        2. 用 Session.from_dict() 反序列化为 Session 实例
        3. 超时的 Session：不加载到内存，同时删除磁盘文件（避免无限积累）
        4. 未超时的 Session：恢复到 self._sessions 字典

        为什么超时的不恢复？
        → 如果用户 2 天前的会话已超时，恢复它没有意义，只占内存
        → 顺便清理磁盘文件，防止 .openclaw-sessions/ 目录无限增长
        """
        all_data = await session_load_all()  # 从磁盘读取所有 Session 数据

        restored = 0
        for data in all_data:
            session = Session.from_dict(data)  # 反序列化恢复（包含完整 messages）

            if session.is_expired(self._session_ttl):
                # 超时的 Session：不恢复到内存，清理磁盘文件
                await session_delete(session.session_id)
                print(f"[SessionManager] 清理过期 Session: {session.session_id}")
            else:
                # 未超时的 Session：恢复到内存字典
                self._sessions[session.session_id] = session
                restored += 1

        print(f"[SessionManager] 启动恢复完成，共恢复 {restored} 个历史 Session")

    async def flush_session(self, session: Session) -> None:
        """
        把指定 Session 的完整状态写入磁盘（Write-Through）。

        调用时机（调用方负责在以下每个动作之后调用）：
        - session.add_user_message() 之后
        - session.add_assistant_message() 之后
        - session.add_tool_result() 之后

        为什么每条消息都写盘？
        → 如果只在「一轮完成后」写盘，服务在 LLM 生成中途崩溃，本轮用户消息就丢了
        → Write-Through 保证：最多丢最后一条正在处理的消息
        """
        await session_save(session.to_full_dict())  # 序列化 + 异步写文件

    def _build_system_prompt(self) -> str:
        """
        把基础 System Prompt 和当前最新记忆拼接，生成完整 System Prompt。
        每次创建新 Session 时调用（在 Session 存续期间不重建，避免破坏对话连贯性）。
        """
        recent_memories = memory_load_recent(limit=MEMORY_INJECT_LIMIT)

        if not recent_memories:
            return self._base_system_prompt  # 没有记忆，直接返回基础 Prompt

        # 每条记忆格式化为 "- [分类] 内容" 的列表项
        memory_lines = [
            f"- [{item['category']}] {item['content']}"
            for item in recent_memories
        ]
        memory_block = "\n".join(memory_lines)

        return (
            f"{self._base_system_prompt}\n\n"
            f"## 已知背景信息（来自长期记忆）\n"
            f"{memory_block}"
        )

    async def create_session(self, session_id: Optional[str] = None) -> Session:
        """
        创建一个新会话，并立即写盘（持久化新 Session）。

        Upgrade03 改动：改为 async（内部调用了 async 的 flush_session）

        参数：
            session_id: 可选，指定 session_id；不传则自动生成 UUID 前 8 位
                        Gateway 会用 WebSocket 连接标识作为 session_id；
                        命令行模式下不传，自动生成即可
        """
        if session_id is None:
            # uuid4() 随机生成，取前 8 位：16^8 ≈ 42 亿种组合，日常使用碰撞概率极低
            session_id = str(uuid.uuid4())[:8]

        system_prompt = self._build_system_prompt()  # 注入最新记忆构建完整 Prompt
        session = Session(session_id=session_id, system_prompt=system_prompt)

        self._sessions[session_id] = session  # 注册到内存字典

        # 新 Session 立即写盘：即使服务马上崩溃，这个 Session 也不会丢失
        await self.flush_session(session)

        print(f"[SessionManager] 新建会话: {session_id}")
        return session

    def get_session(self, session_id: str) -> Optional[Session]:
        """通过 session_id 查找已有会话，不存在返回 None（与 Step10 一致）"""
        return self._sessions.get(session_id)  # dict.get() 不存在时返回 None，不抛异常

    async def get_or_create(self, session_id: str) -> Session:
        """
        查找已有会话；不存在则创建新会话。
        Upgrade03 改动：改为 async（内部调用了 async 的 create_session）

        这是 Gateway 最常用的方法：
        - 第一次收到某用户消息 → 创建新会话（写盘）
        - 后续消息 → 返回已有会话（直接从内存拿，包含完整历史）
        """
        existing = self.get_session(session_id)
        if existing is not None:
            return existing  # 已存在，直接返回内存中的 Session
        return await self.create_session(session_id=session_id)  # 创建并写盘

    def list_sessions(self) -> list[dict]:
        """返回所有活跃会话的摘要列表（与 Step10 完全一致）"""
        return [s.to_dict() for s in self._sessions.values()]

    async def cleanup_expired(self) -> int:
        """
        清理所有超时会话（内存 + 磁盘同时清理）。
        Upgrade03 改动：改为 async，删磁盘文件时调用 async 的 session_delete

        返回：本次清理的会话数量
        """
        # 找出所有超时的 session_id
        expired_ids = [
            sid for sid, session in self._sessions.items()
            if session.is_expired(self._session_ttl)
        ]

        for sid in expired_ids:
            del self._sessions[sid]     # 从内存字典中删除
            await session_delete(sid)   # 从磁盘删除对应 JSON 文件
            print(f"[SessionManager] 清理超时会话: {sid}")

        if expired_ids:
            print(f"[SessionManager] 共清理 {len(expired_ids)} 个，剩余 {len(self._sessions)} 个")

        return len(expired_ids)  # 返回清理数量，方便调用方记录日志

    def session_count(self) -> int:
        """返回当前活跃会话总数（与 Step10 完全一致）"""
        return len(self._sessions)

    # ── Upgrade04 新增：相关性记忆注入 ─────────────────────────────────────

    def inject_relevant_memory(self, session: "Session", user_message: str) -> None:
        """
        根据用户最新消息，把相关记忆注入到 Session 的 System Prompt（第一条 system 消息）。

        调用时机（由 gateway.py 在收到用户消息后、调用 agent.run_turn 前调用）：
            session_manager.inject_relevant_memory(session, user_text)

        工作流程：
        1. 用 user_message 做 FTS5 相关性搜索，找出最相关的 Top-5 条记忆
        2. 计算记忆块的 token 数（用 tiktoken，Upgrade02 已安装）
        3. 超出 MEMORY_TOKEN_BUDGET 时截断（保留最相关的，丢弃不相关的）
        4. 替换 session.messages[0]（system 消息）里的记忆块

        参数：
            session:      要注入的 Session 实例
            user_message: 用户刚刚发来的消息（用于相关性匹配）

        为什么每轮都重新注入？
        → 用户的话题可能从「Python 编程」切换到「旅行计划」
        → 每轮根据最新消息重新筛选，确保注入的始终是当前话题最相关的记忆
        → 只更新 system 消息（messages[0]），不改变对话历史（messages[1:]）
        """
        from core.memory_store import memory_search  # 局部 import，避免循环引用

        try:
            import tiktoken  # Upgrade02 已安装：用于计算 token 数
            enc = tiktoken.get_encoding("cl100k_base")  # GPT-4 / Claude 系列通用的 tokenizer
        except ImportError:
            # tiktoken 未安装（极少情况）：跳过相关性注入，不影响主流程
            return

        # 用用户消息做相关性搜索（FTS5 优先，fallback 到字符串包含）
        relevant = memory_search(user_message, top_k=5)

        if not relevant:
            # 没有相关记忆：把 system 消息恢复为基础 System Prompt（去掉记忆块）
            session.messages[0] = {
                "role": "system",
                "content": self._base_system_prompt
            }
            return

        # 按 token 预算过滤：超出预算时截断，保留最相关的（列表前面的相关性更高）
        memory_lines = []
        total_tokens = 0
        for item in relevant:
            line = f"- [{item['category']}] {item['content']}"
            line_tokens = len(enc.encode(line))  # 计算这一行的 token 数
            if total_tokens + line_tokens > MEMORY_TOKEN_BUDGET:
                break  # 超出预算，停止添加
            memory_lines.append(line)
            total_tokens += line_tokens

        if not memory_lines:
            # 第一条记忆就超出预算（极端情况）：使用基础 Prompt，不注入记忆
            session.messages[0] = {"role": "system", "content": self._base_system_prompt}
            return

        # 构建含相关记忆的完整 System Prompt
        memory_block = "\n".join(memory_lines)
        new_system_content = (
            f"{self._base_system_prompt}\n\n"
            f"## 相关背景信息（来自长期记忆）\n"
            f"{memory_block}"
        )

        # 替换 session 第一条 system 消息（不影响后续对话历史）
        session.messages[0] = {"role": "system", "content": new_system_content}