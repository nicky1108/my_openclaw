"""
tools/spawn_tools.py — 子代理工具（Upgrade 21）

提供：
  - spawn_agent：生成单个子代理串行执行（21A）
  - spawn_agents_parallel：并发生成多个子代理（21B）
"""

import asyncio
import logging
from typing import Any

from core.sub_agent import SubAgentRunner, _current_spawn_depth, MAX_SPAWN_DEPTH

logger = logging.getLogger(__name__)

# ── spawn_agent（21A 串行版）─────────────────────────────────────────────────

SPAWN_AGENT_SCHEMA = {
    "name": "spawn_agent",
    "description": (
        "生成一个子代理（Sub-Agent）来处理独立子任务，等待完成后返回结果。"
        "适用场景：\n"
        "  - 需要独立 context 处理子任务（不污染主对话历史）\n"
        "  - 需要定制「专家角色」system_prompt 来处理特定任务\n"
        "  - 把复杂任务分解后分给子代理逐步完成\n"
        "注意：子代理有最大轮次限制（默认 10），超过后自动终止并返回进展。\n"
        "子代理内不允许超过 3 层递归 spawn（防止无限嵌套）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "交给子代理的任务描述（自然语言，子代理会把这条作为第一条用户消息）",
            },
            "system_prompt": {
                "type": "string",
                "description": "子代理的专属 system_prompt，可以定制角色（如「你是数据分析专家」）。为空时使用默认。",
                "default": "",
            },
            "max_turns": {
                "type": "integer",
                "description": "子代理最大执行轮次（1~20，默认 10）",
                "default": 10,
                "minimum": 1,
                "maximum": 20,
            },
            "allowed_tools": {
                "type": "array",
                "items": {"type": "string"},
                "description": "子代理允许使用的工具名列表（空列表表示继承主代理全部工具）",
                "default": [],
            },
        },
        "required": ["task"],
    },
}


async def spawn_agent(
    args: dict,                       # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",               # 工作目录（不需要使用）
    context: dict[str, Any] = None,   # 框架注入，包含 llm_client、tool_registry
) -> str:
    """
    生成单个子代理，串行等待完成，返回结果。
    """
    # 从 args 中提取参数
    task = args.get("task", "")                           # 子任务描述（必填）
    system_prompt = args.get("system_prompt", "")         # 专属 system_prompt（可选，默认空字符串）
    max_turns = args.get("max_turns", 10)                 # 最大轮次（可选，默认 10）
    allowed_tools = args.get("allowed_tools")             # 工具白名单（可选，None 表示全部）

    # 检查嵌套深度（防止无限递归）
    current_depth = _current_spawn_depth.get(0)
    if current_depth >= MAX_SPAWN_DEPTH:
        return (
            f"[spawn_agent] 已达到最大嵌套深度 {MAX_SPAWN_DEPTH}，"
            "禁止继续递归 spawn。请直接在当前代理里完成任务。"
        )

    # 从 context 里取出 llm_client 和 tool_registry（由框架注入）
    llm_client = context.get("llm_client") if context else None
    tool_registry = context.get("tool_registry") if context else None

    if llm_client is None or tool_registry is None:
        logger.error("[spawn_agent] llm_client 或 tool_registry 未在 context 中注入")
        return "[spawn_agent] 内部错误：缺少 llm_client 或 tool_registry，无法创建子代理"

    # 创建子代理实例
    runner = SubAgentRunner(
        task=task,
        system_prompt=system_prompt,
        max_turns=max_turns,
        allowed_tools=allowed_tools if allowed_tools else None,   # 空列表转 None（表示全部）
        llm_client=llm_client,
        tool_registry=tool_registry,
    )

    # 在子代理运行时，设置嵌套深度 +1（用 ContextVar 保证异步安全）
    token = _current_spawn_depth.set(current_depth + 1)
    try:
        result = await runner.run()
    finally:
        _current_spawn_depth.reset(token)   # 恢复深度（无论成功失败都要恢复）

    return result


# ── spawn_agents_parallel（21B 并发版）──────────────────────────────────────

SPAWN_AGENTS_PARALLEL_SCHEMA = {
    "name": "spawn_agents_parallel",
    "description": (
        "并发生成多个子代理同时处理多个独立任务，全部完成后返回汇总结果。"
        "适用场景：多个独立任务可以同时跑，不需要互相等待。\n"
        "注意：子代理数量最多 5 个（防止资源过度占用）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "tasks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "task": {"type": "string", "description": "子任务描述"},
                        "system_prompt": {"type": "string", "description": "专属 system_prompt（可选）"},
                        "max_turns": {"type": "integer", "description": "最大轮次（默认 10）", "default": 10},
                    },
                    "required": ["task"],
                },
                "description": "子任务列表，每项包含 task / system_prompt / max_turns",
                "minItems": 1,
                "maxItems": 5,
            },
            "allowed_tools": {
                "type": "array",
                "items": {"type": "string"},
                "description": "所有子代理共同遵守的工具白名单（空表示继承全部）",
                "default": [],
            },
        },
        "required": ["tasks"],
    },
}


async def spawn_agents_parallel(
    args: dict,                       # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",               # 工作目录（不需要使用）
    context: dict[str, Any] = None,   # 框架注入，包含 llm_client、tool_registry
) -> str:
    """
    并发生成多个子代理，等所有子代理完成后汇总返回结果。
    """
    # 从 args 中提取参数
    tasks = args.get("tasks", [])                         # 子任务列表（必填）
    allowed_tools = args.get("allowed_tools")             # 工具白名单（可选，None 表示全部）

    # 检查嵌套深度
    current_depth = _current_spawn_depth.get(0)
    if current_depth >= MAX_SPAWN_DEPTH:
        return (
            f"[spawn_agents_parallel] 已达到最大嵌套深度 {MAX_SPAWN_DEPTH}，"
            "禁止继续 spawn。"
        )

    # 限制子代理数量（防止资源过度占用）
    if len(tasks) > 5:
        tasks = tasks[:5]
        logger.warning("[spawn_agents_parallel] 子代理数量超过 5，已截断为 5 个")

    llm_client = context.get("llm_client") if context else None
    tool_registry = context.get("tool_registry") if context else None
    if llm_client is None or tool_registry is None:
        return "[spawn_agents_parallel] 内部错误：缺少 llm_client 或 tool_registry"

    # 创建所有子代理实例
    runners = [
        SubAgentRunner(
            task=t.get("task", ""),
            system_prompt=t.get("system_prompt", ""),
            max_turns=t.get("max_turns", 10),
            allowed_tools=allowed_tools if allowed_tools else None,
            llm_client=llm_client,
            tool_registry=tool_registry,
        )
        for t in tasks
    ]

    # 设置嵌套深度 +1
    token = _current_spawn_depth.set(current_depth + 1)
    try:
        # 并发运行所有子代理，return_exceptions=True 防止一个失败影响其他
        raw_results = await asyncio.gather(
            *[r.run() for r in runners],
            return_exceptions=True,
        )
    finally:
        _current_spawn_depth.reset(token)

    # 整理结果（把异常转成错误字符串）
    lines = [f"并发子代理执行完毕（共 {len(tasks)} 个子任务）：\n"]
    for i, (task_conf, result) in enumerate(zip(tasks, raw_results)):
        task_desc = task_conf.get("task", "")[:60]
        if isinstance(result, BaseException):
            lines.append(f"--- 子任务 {i+1}（失败）：{task_desc}... ---")
            lines.append(f"错误：{result}")
        else:
            lines.append(f"--- 子任务 {i+1}（成功）：{task_desc}... ---")
            lines.append(str(result))
        lines.append("")

    return "\n".join(lines)


# ── 注册入口 ──────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "spawn_agent": spawn_agent,
    "spawn_agents_parallel": spawn_agents_parallel,
}

SKILL_TOOL_SCHEMAS = [SPAWN_AGENT_SCHEMA, SPAWN_AGENTS_PARALLEL_SCHEMA]
