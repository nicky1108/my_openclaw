"""
tools/cron_tools.py -- 定时任务工具（Upgrade 20）

提供三个工具：
  - schedule_task：注册定时任务
  - list_tasks：列出所有定时任务
  - cancel_task：取消指定定时任务
"""

import logging                                                  # 标准日志模块
from typing import Any                                          # 类型注解（context 参数）
from core.cron_manager import cron_manager                      # 导入全局定时任务管理器单例

logger = logging.getLogger(__name__)                            # 当前模块的 logger

# ── 工具 Schema 定义 ──────────────────────────────────────────────────────────
# 这些 schema 会被 server.py 读取并注册到 ToolRegistry，
# 最终传给 LLM 的 function calling 参数，让 LLM 知道有哪些工具可调用

SCHEDULE_TASK_SCHEMA = {
    "name": "schedule_task",                                    # 工具名称
    "description": (                                            # 工具描述，LLM 根据这段文字判断何时调用
        "注册一个定时任务：在指定时间自动执行一条指令。"
        "触发时，description 会作为一条用户消息被 Agent 处理，结果发给指定渠道。"
        "支持三种调度格式：\n"
        "  cron: 0 8 * * *        -- 每天 8 点执行（标准 cron 5 段表达式）\n"
        "  interval: 3600         -- 每 3600 秒（1 小时）执行一次\n"
        "  once: 2026-04-01 09:00 -- 指定时间执行一次"
    ),
    "parameters": {                                             # 参数定义（JSON Schema 格式）
        "type": "object",
        "properties": {
            "task_id": {                                        # 任务唯一标识
                "type": "string",
                "description": "任务唯一标识，自定义命名（如 morning_report、disk_check），用于后续修改/取消",
            },
            "description": {                                    # 任务执行内容
                "type": "string",
                "description": "任务执行内容：一条自然语言指令，触发时 Agent 会执行这条指令",
            },
            "schedule": {                                       # 调度时间
                "type": "string",
                "description": "调度时间，支持 cron / interval / once 三种格式",
            },
            "channel_id": {                                     # 结果发往的渠道
                "type": "string",
                "description": "执行结果发给哪个渠道（如 terminal、dingtalk），默认 terminal",
                "default": "terminal",
            },
            "user_id": {                                        # 结果发给的用户
                "type": "string",
                "description": "执行结果发给哪个用户（渠道内的用户 ID），默认 local",
                "default": "local",
            },
        },
        "required": ["task_id", "description", "schedule"],     # 必填参数列表
    },
}

LIST_TASKS_SCHEMA = {
    "name": "list_tasks",                                       # 工具名称
    "description": "列出当前所有注册的定时任务，包括 task_id、调度时间、下次执行时间。",  # 工具描述
    "parameters": {                                             # 无参数
        "type": "object",
        "properties": {},
        "required": [],
    },
}

CANCEL_TASK_SCHEMA = {
    "name": "cancel_task",                                      # 工具名称
    "description": "取消（删除）指定 task_id 的定时任务。取消后不再自动执行，且从持久化文件删除。",  # 工具描述
    "parameters": {                                             # 需要 task_id 参数
        "type": "object",
        "properties": {
            "task_id": {
                "type": "string",
                "description": "要取消的任务 ID（用 list_tasks 查看当前任务列表）",
            },
        },
        "required": ["task_id"],                                # task_id 必填
    },
}


# ── 工具函数实现 ───────────────────────────────────────────────────────────────
# 每个函数对应一个工具，参数与 schema 中定义的 properties 对应
# 框架约定：handler(args: dict, base_dir: str, context: dict) -> str
# context 参数由 ToolRegistry 框架注入，包含渠道/用户等上下文信息

async def schedule_task(
    args: dict,
    base_dir: str = "",
    context: dict[str, Any] = None,
) -> str:
    """注册定时任务，调用 CronManager 的 add_task 方法"""
    task_id = args.get("task_id", "")
    description = args.get("description", "")
    schedule = args.get("schedule", "")
    channel_id = args.get("channel_id", "terminal")
    user_id = args.get("user_id", "local")
    return cron_manager.add_task(task_id, description, schedule, channel_id, user_id)


async def list_tasks(
    args: dict = None,
    base_dir: str = "",
    context: dict[str, Any] = None,
) -> str:
    """列出所有定时任务，调用 CronManager 的 list_tasks 方法"""
    return cron_manager.list_tasks()


async def cancel_task(
    args: dict,
    base_dir: str = "",
    context: dict[str, Any] = None,
) -> str:
    """取消定时任务，调用 CronManager 的 cancel_task 方法"""
    task_id = args.get("task_id", "")
    return cron_manager.cancel_task(task_id)


# ── 注册入口 ──────────────────────────────────────────────────────────────────
# server.py 通过 SKILL_HANDLERS 和 SKILL_TOOL_SCHEMAS 注册到 ToolRegistry

SKILL_HANDLERS = {                                              # 工具名 -> 处理函数的映射
    "schedule_task": schedule_task,
    "list_tasks": list_tasks,
    "cancel_task": cancel_task,
}

SKILL_TOOL_SCHEMAS = [SCHEDULE_TASK_SCHEMA, LIST_TASKS_SCHEMA, CANCEL_TASK_SCHEMA]  # 所有工具的 schema 列表
