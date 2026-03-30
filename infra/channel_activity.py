# infra/channel_activity.py
# Channel 活跃追踪：记录每个渠道的最近活跃时间
# Step 69 新增：让 Heartbeat 可以判断渠道是否活跃，避免向不活跃渠道发送消息

import sqlite3
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, List

# 模块级 logger
logger = logging.getLogger(__name__)


def _get_db_path(db_path: str = None) -> str:
    """
    获取数据库路径（默认 data/sessions.db）
    
    为什么使用 sessions.db？→ 复用现有的数据库文件，减少文件数量
    channel_activity 表会自动创建，不影响现有数据
    
    参数：
        db_path: 自定义数据库路径（可选）
        
    返回：
        数据库文件路径字符串
    """
    if db_path:
        return db_path
    
    # 尝试查找项目实际路径
    for candidate in ["data/sessions.db", "sessions.db", "data/memory.db"]:
        if Path(candidate).exists():
            return candidate
    
    # 默认使用 data/sessions.db
    return "data/sessions.db"


def _ensure_table(conn: sqlite3.Connection):
    """
    确保 channel_activity 表存在
    
    表结构：
    - channel_id: 渠道唯一标识（主键），如 "dingtalk_abc123"
    - last_seen_at: 最后活跃时间（ISO 格式）
    - message_count: 消息计数（累计收到的消息数）
    - updated_at: 记录更新时间
    
    参数：
        conn: SQLite 连接对象
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS channel_activity (
            channel_id TEXT PRIMARY KEY,
            last_seen_at TEXT NOT NULL,
            message_count INTEGER DEFAULT 0,
            updated_at TEXT NOT NULL
        )
    """)
    conn.commit()


def update_activity(channel_id: str, db_path: str = None) -> None:
    """
    记录渠道的最近活跃时间
    每次收到消息时调用
    
    使用 UPSERT（INSERT ... ON CONFLICT DO UPDATE）：
    - 首次记录：INSERT 新行
    - 后续记录：UPDATE 现有行
    
    参数：
        channel_id: 渠道唯一标识
        db_path: 数据库路径（可选）
    """
    now = datetime.now(timezone.utc).isoformat()
    path = _get_db_path(db_path)

    try:
        # 确保目录存在
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        
        with sqlite3.connect(path) as conn:
            _ensure_table(conn)
            # UPSERT：插入或更新
            conn.execute("""
                INSERT INTO channel_activity (channel_id, last_seen_at, message_count, updated_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(channel_id) DO UPDATE SET
                    last_seen_at = excluded.last_seen_at,
                    message_count = message_count + 1,
                    updated_at = excluded.updated_at
            """, (channel_id, now, now))
        
        logger.debug(f"[ChannelActivity] 更新活跃时间: {channel_id}")
        
    except Exception as e:
        logger.error(f"[ChannelActivity] 更新活跃时间失败: {e}")


def get_last_activity(channel_id: str, db_path: str = None) -> Optional[datetime]:
    """
    获取指定渠道的最后活跃时间
    
    参数：
        channel_id: 渠道唯一标识
        db_path: 数据库路径（可选）
        
    返回：
        最后活跃时间（datetime 对象），如果该渠道从未活跃则返回 None
    """
    path = _get_db_path(db_path)

    try:
        # 数据库文件不存在，说明没有活跃记录
        if not Path(path).exists():
            return None
            
        with sqlite3.connect(path) as conn:
            _ensure_table(conn)
            row = conn.execute(
                "SELECT last_seen_at FROM channel_activity WHERE channel_id = ?",
                (channel_id,)
            ).fetchone()

        if not row:
            return None  # 该渠道没有记录

        # 解析时间字符串
        ts = row[0]
        # 兼容不同时间格式
        if not ts.endswith("+00:00") and not ts.endswith("Z"):
            ts = ts + "+00:00"
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))

    except Exception as e:
        logger.error(f"[ChannelActivity] 查询失败: {e}")
        return None


def get_active_channels(since_hours: int = 24, db_path: str = None) -> List[str]:
    """
    返回 since_hours 小时内活跃过的渠道 ID 列表
    
    用于判断哪些渠道应该接收 Heartbeat 等定时消息
    
    参数：
        since_hours: 时间范围（小时）
        db_path: 数据库路径（可选）
        
    返回：
        活跃渠道 ID 列表
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=since_hours)).isoformat()
    path = _get_db_path(db_path)

    try:
        # 数据库文件不存在，返回空列表
        if not Path(path).exists():
            return []
            
        with sqlite3.connect(path) as conn:
            _ensure_table(conn)
            rows = conn.execute(
                "SELECT channel_id FROM channel_activity WHERE last_seen_at > ?",
                (cutoff,)
            ).fetchall()
        
        return [row[0] for row in rows]

    except Exception as e:
        logger.error(f"[ChannelActivity] 查询活跃渠道失败: {e}")
        return []


def get_channel_stats(channel_id: str, db_path: str = None) -> Optional[dict]:
    """
    获取渠道的详细统计信息
    
    参数：
        channel_id: 渠道唯一标识
        db_path: 数据库路径（可选）
        
    返回：
        统计信息字典，如果渠道不存在则返回 None
    """
    path = _get_db_path(db_path)

    try:
        if not Path(path).exists():
            return None
            
        with sqlite3.connect(path) as conn:
            _ensure_table(conn)
            row = conn.execute(
                "SELECT channel_id, last_seen_at, message_count, updated_at FROM channel_activity WHERE channel_id = ?",
                (channel_id,)
            ).fetchone()

        if not row:
            return None

        return {
            "channel_id": row[0],
            "last_seen_at": row[1],
            "message_count": row[2],
            "updated_at": row[3],
        }

    except Exception as e:
        logger.error(f"[ChannelActivity] 查询统计失败: {e}")
        return None


def get_all_channels(db_path: str = None) -> List[dict]:
    """
    获取所有渠道的活跃信息
    
    参数：
        db_path: 数据库路径（可选）
        
    返回：
        渠道信息列表，每项包含 channel_id, last_seen_at, message_count
    """
    path = _get_db_path(db_path)

    try:
        if not Path(path).exists():
            return []
            
        with sqlite3.connect(path) as conn:
            _ensure_table(conn)
            rows = conn.execute(
                "SELECT channel_id, last_seen_at, message_count FROM channel_activity ORDER BY last_seen_at DESC"
            ).fetchall()
        
        return [
            {
                "channel_id": row[0],
                "last_seen_at": row[1],
                "message_count": row[2],
            }
            for row in rows
        ]

    except Exception as e:
        logger.error(f"[ChannelActivity] 查询所有渠道失败: {e}")
        return []


def is_channel_active(channel_id: str, idle_threshold_hours: int = 24, db_path: str = None) -> bool:
    """
    判断渠道是否活跃（最近 idle_threshold_hours 小时内有消息）
    
    参数：
        channel_id: 渠道唯一标识
        idle_threshold_hours: 空闲阈值（小时）
        db_path: 数据库路径（可选）
        
    返回：
        True = 活跃，False = 不活跃或从未记录
    """
    last_activity = get_last_activity(channel_id, db_path)
    
    if not last_activity:
        return False  # 从未记录，视为不活跃
    
    hours_since = (datetime.now(timezone.utc) - last_activity).total_seconds() / 3600
    return hours_since <= idle_threshold_hours
