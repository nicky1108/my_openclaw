"""
skills/model-usage/tools.py — 模型使用追踪和统计工具

基于 data/logs/trace.jsonl 日志分析模型使用情况。
"""

import json
import logging
import os
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

# 默认日志路径
DEFAULT_TRACE_PATH = "data/logs/trace.jsonl"

# 模型定价（美元/1K tokens）- 大致参考价
MODEL_PRICING = {
    # OpenAI
    "gpt-4o": {"input": 0.0025, "output": 0.01},
    "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
    "gpt-4-turbo": {"input": 0.01, "output": 0.03},
    "gpt-3.5-turbo": {"input": 0.0005, "output": 0.0015},
    # Anthropic
    "claude-3-opus": {"input": 0.015, "output": 0.075},
    "claude-3-sonnet": {"input": 0.003, "output": 0.015},
    "claude-3-haiku": {"input": 0.00025, "output": 0.00125},
    # MiniMax
    "MiniMax-M2.7": {"input": 0.0005, "output": 0.002},
    # Gemini
    "gemini-1.5-pro": {"input": 0.00125, "output": 0.005},
    "gemini-1.5-flash": {"input": 0.000075, "output": 0.0003},
    # 默认
    "default": {"input": 0.001, "output": 0.003},
}


def _load_trace_data(file_path: str) -> list[dict]:
    """加载 trace 日志数据"""
    if not os.path.exists(file_path):
        return []

    records = []
    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return records


def _calculate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """计算成本"""
    pricing = MODEL_PRICING.get(model, MODEL_PRICING["default"])
    input_cost = (prompt_tokens / 1000) * pricing["input"]
    output_cost = (completion_tokens / 1000) * pricing["output"]
    return input_cost + output_cost


def _parse_timestamp(ts_str: str) -> datetime:
    """解析时间戳字符串"""
    try:
        # ISO 格式
        if "T" in ts_str:
            return datetime.fromisoformat(ts_str.replace("Z", "+00:00").replace("+00:00", ""))
    except Exception:
        pass
    return datetime.now()


async def get_usage_summary_handler(params: dict) -> dict:
    """获取使用概览"""
    trace_path = params.get("trace_path", DEFAULT_TRACE_PATH)

    records = _load_trace_data(trace_path)
    if not records:
        return {
            "success": True,
            "data": {
                "message": "没有找到使用记录",
                "total_calls": 0,
                "total_tokens": 0
            }
        }

    # 只统计 session:after 记录（有实际 token 使用）
    after_records = [r for r in records if r.get("stage") == "session:after"]

    total_prompt_tokens = sum(r.get("prompt_tokens", 0) for r in after_records)
    total_completion_tokens = sum(r.get("completion_tokens", 0) for r in after_records)
    total_tokens = total_prompt_tokens + total_completion_tokens

    # 按模型分组
    models_used = set(r.get("model", "unknown") for r in after_records)

    # 计算总成本
    total_cost = 0
    for r in after_records:
        model = r.get("model", "unknown")
        total_cost += _calculate_cost(
            model,
            r.get("prompt_tokens", 0),
            r.get("completion_tokens", 0)
        )

    # 时间范围
    timestamps = [_parse_timestamp(r.get("ts", "")) for r in records]
    if timestamps:
        first_use = min(timestamps).strftime("%Y-%m-%d %H:%M")
        last_use = max(timestamps).strftime("%Y-%m-%d %H:%M")
    else:
        first_use = "N/A"
        last_use = "N/A"

    return {
        "success": True,
        "data": {
            "total_calls": len(after_records),
            "total_prompt_tokens": total_prompt_tokens,
            "total_completion_tokens": total_completion_tokens,
            "total_tokens": total_tokens,
            "estimated_cost_usd": round(total_cost, 4),
            "models_used": list(models_used),
            "time_range": {
                "first_use": first_use,
                "last_use": last_use
            },
            "source_file": trace_path
        }
    }


async def get_model_breakdown_handler(params: dict) -> dict:
    """按模型统计使用情况"""
    trace_path = params.get("trace_path", DEFAULT_TRACE_PATH)

    records = _load_trace_data(trace_path)
    if not records:
        return {"success": True, "data": {"models": [], "message": "没有找到使用记录"}}

    after_records = [r for r in records if r.get("stage") == "session:after"]

    # 按模型分组统计
    model_stats = defaultdict(lambda: {
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost": 0.0
    })

    for r in after_records:
        model = r.get("model", "unknown")
        model_stats[model]["calls"] += 1
        model_stats[model]["prompt_tokens"] += r.get("prompt_tokens", 0)
        model_stats[model]["completion_tokens"] += r.get("completion_tokens", 0)
        model_stats[model]["cost"] += _calculate_cost(
            model,
            r.get("prompt_tokens", 0),
            r.get("completion_tokens", 0)
        )

    # 转换为列表并排序
    result = []
    for model, stats in model_stats.items():
        result.append({
            "model": model,
            "calls": stats["calls"],
            "prompt_tokens": stats["prompt_tokens"],
            "completion_tokens": stats["completion_tokens"],
            "total_tokens": stats["prompt_tokens"] + stats["completion_tokens"],
            "estimated_cost_usd": round(stats["cost"], 4)
        })

    result.sort(key=lambda x: x["total_tokens"], reverse=True)

    return {
        "success": True,
        "data": {
            "models": result,
            "count": len(result)
        }
    }


async def get_daily_usage_handler(params: dict) -> dict:
    """按日期统计使用情况"""
    trace_path = params.get("trace_path", DEFAULT_TRACE_PATH)
    days = params.get("days", 7)

    records = _load_trace_data(trace_path)
    if not records:
        return {"success": True, "data": {"daily": [], "message": "没有找到使用记录"}}

    after_records = [r for r in records if r.get("stage") == "session:after"]

    # 按日期分组
    daily_stats = defaultdict(lambda: {
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0
    })

    for r in after_records:
        ts = _parse_timestamp(r.get("ts", ""))
        date_str = ts.strftime("%Y-%m-%d")
        daily_stats[date_str]["calls"] += 1
        daily_stats[date_str]["prompt_tokens"] += r.get("prompt_tokens", 0)
        daily_stats[date_str]["completion_tokens"] += r.get("completion_tokens", 0)

    # 过滤最近 N 天
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    result = []
    for date, stats in sorted(daily_stats.items(), reverse=True):
        if date >= cutoff:
            result.append({
                "date": date,
                "calls": stats["calls"],
                "prompt_tokens": stats["prompt_tokens"],
                "completion_tokens": stats["completion_tokens"],
                "total_tokens": stats["prompt_tokens"] + stats["completion_tokens"]
            })

    return {
        "success": True,
        "data": {
            "daily": result,
            "days_shown": len(result)
        }
    }


async def get_session_usage_handler(params: dict) -> dict:
    """按会话统计使用情况"""
    trace_path = params.get("trace_path", DEFAULT_TRACE_PATH)
    limit = params.get("limit", 10)

    records = _load_trace_data(trace_path)
    if not records:
        return {"success": True, "data": {"sessions": [], "message": "没有找到使用记录"}}

    after_records = [r for r in records if r.get("stage") == "session:after"]

    # 按会话分组
    session_stats = defaultdict(lambda: {
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "models": set(),
        "last_active": None
    })

    for r in after_records:
        session_id = r.get("session_id", "unknown")
        session_stats[session_id]["calls"] += 1
        session_stats[session_id]["prompt_tokens"] += r.get("prompt_tokens", 0)
        session_stats[session_id]["completion_tokens"] += r.get("completion_tokens", 0)
        session_stats[session_id]["models"].add(r.get("model", "unknown"))

        ts = _parse_timestamp(r.get("ts", ""))
        if session_stats[session_id]["last_active"] is None:
            session_stats[session_id]["last_active"] = ts
        else:
            session_stats[session_id]["last_active"] = max(
                session_stats[session_id]["last_active"], ts
            )

    # 转换为列表并排序
    result = []
    for session_id, stats in session_stats.items():
        result.append({
            "session_id": session_id,
            "calls": stats["calls"],
            "prompt_tokens": stats["prompt_tokens"],
            "completion_tokens": stats["completion_tokens"],
            "total_tokens": stats["prompt_tokens"] + stats["completion_tokens"],
            "models_used": list(stats["models"]),
            "last_active": stats["last_active"].strftime("%Y-%m-%d %H:%M") if stats["last_active"] else "N/A"
        })

    result.sort(key=lambda x: x["total_tokens"], reverse=True)
    result = result[:limit]

    return {
        "success": True,
        "data": {
            "sessions": result,
            "total_sessions": len(session_stats),
            "showing_top": len(result)
        }
    }


async def estimate_cost_handler(params: dict) -> dict:
    """估算指定使用量的成本"""
    model = params.get("model", "gpt-4o")
    prompt_tokens = params.get("prompt_tokens", 0)
    completion_tokens = params.get("completion_tokens", 0)

    cost = _calculate_cost(model, prompt_tokens, completion_tokens)
    pricing = MODEL_PRICING.get(model, MODEL_PRICING["default"])

    return {
        "success": True,
        "data": {
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "pricing_per_1k": pricing,
            "estimated_cost_usd": round(cost, 6)
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "get_usage_summary": get_usage_summary_handler,
    "get_model_breakdown": get_model_breakdown_handler,
    "get_daily_usage": get_daily_usage_handler,
    "get_session_usage": get_session_usage_handler,
    "estimate_cost": estimate_cost_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "get_usage_summary",
        "description": "获取模型使用概览，包括总调用次数、token 使用量、预估成本等。",
        "parameters": {
            "properties": {
                "trace_path": {"type": "string", "description": "trace 日志路径（默认 data/logs/trace.jsonl）"}
            },
            "required": []
        }
    },
    {
        "name": "get_model_breakdown",
        "description": "按模型统计使用情况，显示每个模型的调用次数和 token 消耗。",
        "parameters": {
            "properties": {
                "trace_path": {"type": "string", "description": "trace 日志路径"}
            },
            "required": []
        }
    },
    {
        "name": "get_daily_usage",
        "description": "按日期统计使用情况，显示每日 token 消耗趋势。",
        "parameters": {
            "properties": {
                "trace_path": {"type": "string", "description": "trace 日志路径"},
                "days": {"type": "integer", "description": "显示最近 N 天的数据（默认 7）"}
            },
            "required": []
        }
    },
    {
        "name": "get_session_usage",
        "description": "按会话统计使用情况，显示各会话的 token 消耗排名。",
        "parameters": {
            "properties": {
                "trace_path": {"type": "string", "description": "trace 日志路径"},
                "limit": {"type": "integer", "description": "返回的会话数量上限（默认 10）"}
            },
            "required": []
        }
    },
    {
        "name": "estimate_cost",
        "description": "估算指定使用量的成本。",
        "parameters": {
            "properties": {
                "model": {"type": "string", "description": "模型名称"},
                "prompt_tokens": {"type": "integer", "description": "提示词 token 数"},
                "completion_tokens": {"type": "integer", "description": "完成 token 数"}
            },
            "required": ["model"]
        }
    },
]
