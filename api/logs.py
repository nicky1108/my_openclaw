# api/logs.py
# 日志分析 API：提供历史日志查询和统计数据两个端点
# 供前端日志分析页调用

from fastapi import APIRouter, Query  # FastAPI 路由和查询参数
from datetime import datetime, timezone  # 用于时间解析
from typing import Optional  # 类型注解支持
from logging_.reader import LogReader  # 日志读取器

# 创建路由器，前缀 /api/logs
router = APIRouter(prefix="/api/logs", tags=["logs"])

# 全局 LogReader 实例（单例，复用文件句柄逻辑）
_reader = LogReader(log_dir="logs")


@router.get("")
async def get_logs(
    module: Optional[str] = Query(None, description="过滤模块：llm/tool/session/channel"),
    level: Optional[str] = Query(None, description="过滤级别：DEBUG/INFO/WARNING/ERROR"),
    session_id: Optional[str] = Query(None, description="过滤 session_id"),
    keyword: Optional[str] = Query(None, description="关键词全文搜索"),
    start: Optional[str] = Query(None, description="时间范围起，ISO8601 格式，如 2026-03-30T00:00:00Z"),
    end: Optional[str] = Query(None, description="时间范围止，ISO8601 格式"),
    limit: int = Query(100, ge=1, le=500, description="每页数量，最大 500"),
    offset: int = Query(0, ge=0, description="分页偏移"),
):
    """
    历史日志查询接口
    返回按条件过滤后的日志列表（倒序，最新在前）
    """
    # 解析时间范围字符串为 datetime 对象（带时区）
    start_dt = _parse_dt(start)
    end_dt = _parse_dt(end)

    # 调用 LogReader 过滤日志
    entries = _reader.read(
        module=module,
        level=level,
        session_id=session_id,
        keyword=keyword,
        start=start_dt,
        end=end_dt,
        limit=limit,
        offset=offset,
    )
    return {"entries": entries, "count": len(entries)}


@router.get("/stats")
async def get_log_stats(
    start: Optional[str] = Query(None, description="统计时间范围起，默认今天 00:00"),
    end: Optional[str] = Query(None, description="统计时间范围止，默认当前时间"),
):
    """
    日志统计接口
    返回统计看板所需的 4 个核心指标：Token / 延迟 / 成功率 / 错误数
    """
    # 默认统计范围：今天 00:00 到当前时间
    now = datetime.now(tz=timezone.utc)
    start_dt = _parse_dt(start) or now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_dt = _parse_dt(end) or now

    stats = _reader.stats(start=start_dt, end=end_dt)
    return stats


def _parse_dt(s: Optional[str]) -> Optional[datetime]:
    """
    将 ISO 8601 时间字符串解析为带时区的 datetime 对象
    支持 Z 结尾（UTC）和 +HH:MM 偏移格式
    """
    if not s:
        return None
    try:
        # 将 Z 替换为 +00:00，兼容 Python fromisoformat
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        # 解析失败返回 None，不报错
        return None
