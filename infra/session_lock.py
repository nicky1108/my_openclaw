# infra/session_lock.py
# Session Lock：防止同一 Session 被并发处理（消息串行化）
# Step 71 新增：基于 SQLite 的轻量互斥锁
#
# 解决的问题：
#   用户快速连续发送多条消息时，多个 Agent.run() 可能并发操作同一 Session，
#   导致对话历史写入乱序、LLM 收到不完整的 messages 列表。
#   Session Lock 确保同一 Session 的消息按顺序一条一条处理。
#
# 实现原理：
#   利用 SQLite 的 PRIMARY KEY 唯一约束 + INSERT OR IGNORE：
#   - 插入成功（rowcount=1）→ 获锁成功
#   - 插入失败（rowcount=0）→ 锁已被占用
#   - 超时自动清理（LOCK_TIMEOUT_SECONDS），防止进程崩溃导致死锁
#
# 为什么用 SQLite 而不是 asyncio.Lock：
#   asyncio.Lock 在单进程内有效，但 my_openclaw 未来可能多进程部署，
#   SQLite 文件锁天然支持跨进程互斥，且与现有 sessions.db 复用同一文件。

import sqlite3                       # SQLite 数据库驱动（Python 内置）
import time                          # 时间戳，用于锁超时判断
import os                            # 获取当前进程 PID（记录锁持有者，方便调试）
import logging                       # 标准日志模块
from pathlib import Path             # 路径对象

logger = logging.getLogger(__name__)  # 本模块专属 logger

# 锁超时时间（秒）：超过此时间的锁会被自动清理
# 30 秒足以覆盖绝大多数 Agent.run() 的执行时间
# 如果 Agent 确实需要更久（如复杂多轮工具调用），可在配置中调大
LOCK_TIMEOUT_SECONDS = 30

# 默认数据库路径：复用 sessions.db，减少文件数量
# session_locks 表会自动创建，不影响已有的 session 表
DEFAULT_DB = "data/sessions.db"


def _ensure_table(conn: sqlite3.Connection) -> None:
    """
    确保 session_locks 表存在（首次调用时自动建表）。
    
    表结构：
      - session_id: 被锁定的 Session ID（主键，唯一约束实现互斥）
      - pid:        持有锁的进程 PID（用于调试，非核心逻辑）
      - locked_at:  加锁时间（epoch 秒，用于超时清理）
    
    参数：
        conn: SQLite 连接对象
    """
    # CREATE TABLE IF NOT EXISTS：幂等操作，多次调用不报错
    conn.execute("""
        CREATE TABLE IF NOT EXISTS session_locks (
            session_id TEXT PRIMARY KEY,
            pid        INTEGER NOT NULL,
            locked_at  REAL NOT NULL
        )
    """)
    conn.commit()  # DDL 语句也需要 commit（SQLite 默认 autocommit=off in transaction）


def acquire(session_id: str, db_path: str = DEFAULT_DB) -> bool:
    """
    尝试获取 Session 锁。
    
    利用 SQLite PRIMARY KEY 唯一约束实现互斥：
    - INSERT OR IGNORE：session_id 不存在时插入成功（获锁）
    - session_id 已存在时静默跳过（获锁失败），不抛异常
    
    每次 acquire 前自动清理超时的锁记录，防止死锁：
    - 进程崩溃时不会调用 release()，锁记录会残留
    - 超时清理确保 LOCK_TIMEOUT_SECONDS 后自动解锁
    
    参数：
        session_id: 要锁定的 Session ID
        db_path:    SQLite 数据库路径（默认 data/sessions.db）
    
    返回：
        True  — 成功获取锁（可以开始处理该 Session 的消息）
        False — 锁已被占用（该 Session 正在被另一个消息处理中）
    """
    now = time.time()   # 当前时间戳
    pid = os.getpid()   # 当前进程 PID（记录锁持有者）

    # 确保数据库目录存在（首次运行时 data/ 目录可能不存在）
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    try:
        with sqlite3.connect(db_path) as conn:
            _ensure_table(conn)  # 确保 session_locks 表存在

            # 清理超时的锁记录（防死锁：进程崩溃后锁不会被释放）
            # 只删除 locked_at 早于（当前时间 - 超时时间）的记录
            conn.execute(
                "DELETE FROM session_locks WHERE locked_at < ?",
                (now - LOCK_TIMEOUT_SECONDS,)  # 超时阈值
            )

            # 尝试插入锁记录（INSERT OR IGNORE：已存在时静默跳过）
            # PRIMARY KEY 唯一约束保证同一 session_id 只能有一条记录
            result = conn.execute(
                "INSERT OR IGNORE INTO session_locks (session_id, pid, locked_at) "
                "VALUES (?, ?, ?)",
                (session_id, pid, now)
            )
            conn.commit()  # 提交事务（确保锁记录可见）

            # rowcount=1 表示插入成功（session_id 之前不存在）→ 获锁成功
            # rowcount=0 表示插入被忽略（session_id 已存在）→ 锁已被占用
            got_lock = result.rowcount > 0

            if got_lock:
                logger.debug(f"[SessionLock] 获取锁: {session_id[:24]}")
            else:
                logger.debug(f"[SessionLock] 锁已被占用: {session_id[:24]}")

            return got_lock

    except Exception as e:
        # 数据库异常时不应阻止消息处理，降级为"获锁成功"
        # 宁可偶尔并发也不能因为锁模块故障导致所有消息卡住
        logger.error(f"[SessionLock] acquire 异常，降级放行: {e}")
        return True


def release(session_id: str, db_path: str = DEFAULT_DB) -> None:
    """
    释放 Session 锁（删除锁记录）。
    
    必须在消息处理完成后调用（包括异常情况），
    通常放在 try-finally 块的 finally 中确保释放。
    
    参数：
        session_id: 要释放的 Session ID
        db_path:    SQLite 数据库路径
    """
    try:
        with sqlite3.connect(db_path) as conn:
            # DELETE 删除锁记录，允许其他消息获取该 Session 的锁
            conn.execute(
                "DELETE FROM session_locks WHERE session_id = ?",
                (session_id,)
            )
            conn.commit()  # 提交删除

        logger.debug(f"[SessionLock] 释放锁: {session_id[:24]}")

    except Exception as e:
        # 释放失败时只记录错误，不抛异常
        # 即使释放失败，LOCK_TIMEOUT_SECONDS 后也会被自动清理
        logger.error(f"[SessionLock] 释放锁失败: {e}")
