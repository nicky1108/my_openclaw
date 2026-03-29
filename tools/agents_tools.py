"""
agents_tools.py — agents_list 工具

让 Agent 可以查询系统中注册了哪些可用的子 Agent，
配合 spawn_agent / spawn_agents_parallel 使用。
参考 openclaw src/tools/agents.ts
"""

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)


async def agents_list(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（此工具不需要 context）
) -> str:
    """
    查询系统中所有已注册的可用 Agent。
    返回 JSON 格式的 Agent 列表（名称、描述、状态）。
    """
    from core.agent_registry import AgentRegistry  # 延迟导入，避免循环依赖

    # 获取 Agent 注册中心单例
    registry = AgentRegistry.get_instance()
    all_agents = registry.list_all()

    if not all_agents:
        # 没有注册任何 Agent 时返回空列表，不报错
        return json.dumps(
            {"agents": [], "total": 0, "note": "当前没有注册任何子 Agent"},
            ensure_ascii=False,
        )

    # 可选：只过滤指定状态（idle / busy）
    filter_status = args.get("status")  # 可选：只返回 idle / busy 状态的 Agent

    agent_list = []
    for agent in all_agents:
        if filter_status and agent.status != filter_status:
            # 状态过滤：跳过不匹配的 Agent
            continue
        # 构造返回的 Agent 信息
        agent_list.append({
            "name": agent.name,              # spawn_agent 时使用此名称
            "description": agent.description, # 功能描述（帮助 LLM 决策）
            "status": agent.status,           # idle / busy
            "model": agent.model,             # 使用的模型（供参考）
        })

    result = {
        "agents": agent_list,
        "total": len(agent_list),
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 注册入口 ──────────────────────────────────────────────────────────────────

# Tool Schema（注册给 LLM 使用）
SKILL_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "agents_list",
            "description": (
                "查询系统中所有可用的子 Agent 列表。"
                "返回每个 Agent 的名称（用于 spawn_agent）、功能描述和当前状态（idle/busy）。"
                "在调用 spawn_agent 之前，可以先用此工具查询有哪些可用 Agent。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["idle", "busy"],
                        "description": "可选：只返回指定状态的 Agent（不填返回全部）",
                    }
                },
            },
        },
    },
]

# Handler 映射（工具名 → 处理函数）
SKILL_HANDLERS = {
    "agents_list": agents_list,
}
