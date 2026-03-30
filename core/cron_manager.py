"""
core/cron_manager.py -- 定时任务管理器（Upgrade 20）

功能：
  1. 封装 apscheduler AsyncIOScheduler，管理定时任务的生命周期
  2. 持久化任务到 crons.json，重启后自动恢复
  3. 提供 add_task / cancel_task / list_tasks 接口，供工具层调用

设计原则：
  定时任务触发时，把任务的 description 作为一条「模拟用户消息」注入 Agent，
  Agent 处理后把结果发给指定渠道。这样 Agent 的「定时执行」与「用户触发」
  走同一套处理路径，不需要额外的执行逻辑。
"""

import asyncio                                                  # 异步事件循环（回调执行需要）
import json                                                     # JSON 序列化/反序列化（crons.json 读写）
import logging                                                  # 标准日志模块
import time                                                     # 生成时间戳（用于消息 ID）
import pathlib                                                  # 路径对象（比 os.path 更方便）
from datetime import datetime                                   # 日期时间解析（once 格式需要）
from typing import Any, Callable, Awaitable                     # 类型注解（回调函数签名）

from apscheduler.schedulers.asyncio import AsyncIOScheduler     # asyncio 兼容的调度器
from apscheduler.triggers.cron import CronTrigger               # cron 表达式触发器
from apscheduler.triggers.interval import IntervalTrigger       # 固定间隔触发器
from apscheduler.triggers.date import DateTrigger               # 指定时间一次性触发器

logger = logging.getLogger(__name__)                            # 当前模块的 logger

# crons.json 的存储路径（放在项目根目录，可见可读，方便人工排查）
CRONS_FILE = pathlib.Path("crons.json")


class CronManager:
    """
    定时任务管理器。
    管理 apscheduler 调度器，并把任务配置持久化到 crons.json。
    """

    def __init__(self):
        # AsyncIOScheduler：与 asyncio 事件循环集成的调度器
        # 为什么不用 BackgroundScheduler：BackgroundScheduler 开独立线程，
        # 与 asyncio 程序配合复杂；AsyncIOScheduler 直接在同一事件循环里运行，更简单
        self._scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")  # 指定时区为上海

        # 任务回调函数（由外部注入）：接受 task_id, description, channel_id, user_id
        # 触发时调用这个函数，由 gateway 负责把 description 注入 Agent 执行
        self._task_callback: Callable[[str, str, str, str], Awaitable[None]] | None = None  # 初始为空

    def set_task_callback(self, callback: Callable[[str, str, str, str], Awaitable[None]]) -> None:
        """
        设置任务触发时的回调函数。
        必须在 start() 之前调用，否则任务触发时没有回调可用。
        callback 签名：async def cb(task_id, description, channel_id, user_id) -> None
        """
        self._task_callback = callback  # 保存回调函数，触发时调用

    def start(self) -> None:
        """
        启动调度器，并从 crons.json 恢复已有任务。
        在 server.py 的 startup 阶段调用。
        """
        self._scheduler.start()                     # 启动 apscheduler 调度器
        logger.info("[cron] 调度器已启动")
        self._restore_from_file()                    # 读取持久化文件，恢复上次注册的任务

    def stop(self) -> None:
        """停止调度器，在服务关闭时调用"""
        self._scheduler.shutdown(wait=False)         # 不等待正在执行的任务完成，直接关闭
        logger.info("[cron] 调度器已停止")

    # ── 任务管理接口 ───────────────────────────────────────────────────────────

    def add_task(
        self,
        task_id: str,
        description: str,
        schedule: str,
        channel_id: str,
        user_id: str,
    ) -> str:
        """
        注册定时任务，并持久化到 crons.json。

        schedule 格式（三种）：
          "cron: 0 8 * * *"         -- cron 表达式（每天 8 点）
          "interval: 600"           -- 每 600 秒执行一次
          "once: 2026-04-01 09:00"  -- 指定时间执行一次

        返回：成功/失败的描述字符串（给 LLM 看的）
        """
        # 解析 schedule 字符串，生成 apscheduler trigger 对象
        try:
            trigger = self._parse_schedule(schedule)  # 解析失败会抛 ValueError
        except ValueError as e:
            return f"[schedule_task] schedule 格式错误：{e}"  # 返回友好错误信息

        # 检查 task_id 是否已存在（防止重复注册导致调度器报错）
        if self._scheduler.get_job(task_id):
            return f"[schedule_task] 任务 {task_id!r} 已存在，请先取消再重新注册，或换一个 task_id"

        # 注册到 apscheduler 调度器
        self._scheduler.add_job(
            self._on_trigger,                         # 触发时调用的异步函数
            trigger=trigger,                          # 触发器对象（cron/interval/date）
            id=task_id,                               # 用 task_id 作为 job id，方便后续查找/取消
            kwargs={                                  # 触发时传给 _on_trigger 的关键字参数
                "task_id": task_id,
                "description": description,
                "channel_id": channel_id,
                "user_id": user_id,
            },
            misfire_grace_time=60,                    # 允许最多延迟 60s 触发（应对短暂系统繁忙）
            replace_existing=False,                   # 不替换同名 job（上面已检查不存在）
        )

        # 写入持久化文件，确保重启后能恢复
        self._save_task(task_id, description, schedule, channel_id, user_id)

        logger.info(f"[cron] 注册任务：{task_id}，schedule={schedule!r}")
        return f"定时任务已注册：{task_id}，调度：{schedule}"

    def cancel_task(self, task_id: str) -> str:
        """取消定时任务，并从 crons.json 删除"""
        job = self._scheduler.get_job(task_id)        # 在调度器中查找该任务
        if not job:
            return f"[cancel_task] 任务 {task_id!r} 不存在"  # 任务不存在，返回提示
        self._scheduler.remove_job(task_id)            # 从 apscheduler 调度器中删除
        self._delete_task_from_file(task_id)           # 从 crons.json 持久化文件中删除
        logger.info(f"[cron] 取消任务：{task_id}")
        return f"定时任务已取消：{task_id}"

    def list_tasks(self) -> str:
        """返回所有定时任务的格式化列表字符串，供 LLM 阅读"""
        jobs = self._scheduler.get_jobs()              # 获取调度器中所有 job
        if not jobs:
            return "当前没有注册的定时任务。"

        lines = [f"当前定时任务（共 {len(jobs)} 个）：\n"]  # 开头显示总数
        for job in jobs:
            kwargs = job.kwargs or {}                  # 获取 job 的关键字参数
            desc = kwargs.get("description", "（无描述）")  # 取任务描述
            channel = kwargs.get("channel_id", "unknown")  # 取渠道 ID
            # 使用 getattr 避免 APScheduler 版本差异导致的属性访问问题
            next_run = getattr(job, 'next_run_time', None)
            # 格式化下次执行时间为可读字符串
            next_run_str = next_run.strftime("%Y-%m-%d %H:%M:%S") if next_run else "未启动"
            lines.append(f"  [{job.id}]")              # 任务 ID
            lines.append(f"    描述：{desc[:80]}{'...' if len(desc) > 80 else ''}")   # 描述截断到 80 字符
            lines.append(f"    渠道：{channel}")        # 目标渠道
            lines.append(f"    下次执行：{next_run_str}")  # 下次触发时间
            lines.append("")                           # 空行分隔
        return "\n".join(lines)                        # 拼接为多行文本

    # ── 触发回调 ───────────────────────────────────────────────────────────────

    async def _on_trigger(
        self, task_id: str, description: str, channel_id: str, user_id: str
    ) -> None:
        """
        apscheduler 触发定时任务时的回调。
        把 description 作为模拟用户消息，通过回调函数注入 Agent 执行。
        """
        logger.info(f"[cron] 任务触发：{task_id}，description={description[:60]}...")

        if self._task_callback is None:
            # 回调未设置，说明 start() 之前没有调用 set_task_callback()
            logger.error("[cron] 任务回调未设置，无法执行任务！请在 start() 之前调用 set_task_callback()")
            return

        try:
            # 调用外部注入的回调函数，把任务信息传出去
            await self._task_callback(task_id, description, channel_id, user_id)
        except Exception as e:
            # 捕获所有异常，防止单个任务失败影响调度器
            logger.error(f"[cron] 任务 {task_id!r} 执行失败：{e}", exc_info=True)

    # ── 持久化逻辑 ─────────────────────────────────────────────────────────────

    def _load_crons_file(self) -> dict:
        """读取 crons.json，如果不存在返回空结构"""
        if not CRONS_FILE.exists():
            return {"tasks": []}                       # 文件不存在，返回空任务列表
        try:
            return json.loads(CRONS_FILE.read_text(encoding="utf-8"))  # 解析 JSON 内容
        except Exception as e:
            # JSON 解析失败（文件损坏等），不崩溃，返回空数据
            logger.warning(f"[cron] 读取 crons.json 失败，使用空数据：{e}")
            return {"tasks": []}

    def _save_crons_file(self, data: dict) -> None:
        """把数据写入 crons.json，JSON 格式美化缩进方便人工阅读"""
        CRONS_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),  # ensure_ascii=False 保留中文
            encoding="utf-8",
        )

    def _save_task(
        self, task_id: str, description: str, schedule: str, channel_id: str, user_id: str
    ) -> None:
        """把新任务追加到 crons.json"""
        data = self._load_crons_file()                 # 读取现有数据
        # 如果 task_id 已存在（理论上不应该，add_task 已有前置检查），覆盖旧记录
        data["tasks"] = [t for t in data["tasks"] if t.get("task_id") != task_id]
        data["tasks"].append({                         # 追加新任务记录
            "task_id": task_id,
            "description": description,
            "schedule": schedule,
            "channel_id": channel_id,
            "user_id": user_id,
            "created_at": datetime.now().isoformat(),  # 记录创建时间，方便排查
        })
        self._save_crons_file(data)                    # 写入文件

    def _delete_task_from_file(self, task_id: str) -> None:
        """从 crons.json 删除指定 task_id 的记录"""
        data = self._load_crons_file()                 # 读取现有数据
        # 过滤掉目标 task_id，保留其余任务
        data["tasks"] = [t for t in data["tasks"] if t.get("task_id") != task_id]
        self._save_crons_file(data)                    # 写回文件

    def _restore_from_file(self) -> None:
        """
        从 crons.json 恢复任务到 apscheduler。
        server.py 启动时调用，确保重启后定时任务不丢失。
        """
        data = self._load_crons_file()                 # 读取持久化数据
        tasks = data.get("tasks", [])                  # 获取任务列表
        if not tasks:
            return                                     # 没有持久化任务，直接返回

        restored = 0                                   # 成功恢复的任务计数
        for task in tasks:
            task_id = task.get("task_id", "")           # 任务唯一标识
            description = task.get("description", "")   # 任务描述（触发时注入 Agent）
            schedule = task.get("schedule", "")         # 调度时间表达式
            channel_id = task.get("channel_id", "terminal")  # 目标渠道，默认 terminal
            user_id = task.get("user_id", "local")      # 目标用户，默认 local

            if not task_id or not schedule:
                # 缺少必要字段，跳过这条无效记录
                logger.warning(f"[cron] 跳过无效的持久化任务：{task}")
                continue

            try:
                trigger = self._parse_schedule(schedule)  # 解析调度时间
                self._scheduler.add_job(
                    self._on_trigger,                  # 触发时的回调函数
                    trigger=trigger,                   # 触发器
                    id=task_id,                        # job ID
                    kwargs={                           # 回调参数
                        "task_id": task_id,
                        "description": description,
                        "channel_id": channel_id,
                        "user_id": user_id,
                    },
                    misfire_grace_time=60,             # 允许延迟 60s
                    replace_existing=True,             # 恢复时允许覆盖（防止重复恢复）
                )
                restored += 1                          # 恢复成功，计数 +1
            except Exception as e:
                # 单条恢复失败不影响其他任务
                logger.error(f"[cron] 恢复任务 {task_id!r} 失败：{e}", exc_info=True)

        logger.info(f"[cron] 从 crons.json 恢复了 {restored} 个定时任务")

    # ── 调度时间解析 ───────────────────────────────────────────────────────────

    def _parse_schedule(self, schedule: str):
        """
        解析 schedule 字符串，返回 apscheduler trigger 对象。

        支持格式：
          "cron: 0 8 * * *"         -> CronTrigger（标准 5 段 cron 表达式）
          "interval: 600"           -> IntervalTrigger（每 N 秒）
          "once: 2026-04-01 09:00"  -> DateTrigger（指定时间一次）

        抛出 ValueError 表示格式不合法。
        """
        schedule = schedule.strip()                    # 去除首尾空白

        if schedule.startswith("cron:"):
            # ── cron 模式：标准 5 段表达式（分 时 日 月 周）──
            cron_expr = schedule[len("cron:"):].strip()  # 提取 cron 表达式部分
            parts = cron_expr.split()                  # 按空格拆分为 5 段
            if len(parts) != 5:
                raise ValueError(f"cron 表达式必须是 5 段（分 时 日 月 周），当前：{cron_expr!r}")
            minute, hour, day, month, day_of_week = parts  # 解构 5 个字段
            return CronTrigger(
                minute=minute, hour=hour, day=day,
                month=month, day_of_week=day_of_week,
                timezone="Asia/Shanghai",              # 使用上海时区
            )

        elif schedule.startswith("interval:"):
            # ── interval 模式：固定间隔（秒）──
            seconds_str = schedule[len("interval:"):].strip()  # 提取秒数部分
            try:
                seconds = int(seconds_str)             # 转为整数
            except ValueError:
                raise ValueError(f"interval 后面必须是整数秒数，当前：{seconds_str!r}")
            if seconds < 10:
                raise ValueError("interval 最小 10 秒，防止过于频繁")  # 安全限制
            return IntervalTrigger(seconds=seconds)    # 创建间隔触发器

        elif schedule.startswith("once:"):
            # ── once 模式：指定时间一次性触发 ──
            dt_str = schedule[len("once:"):].strip()   # 提取时间字符串
            try:
                dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M")  # 按固定格式解析
            except ValueError:
                raise ValueError(f"once 时间格式必须是 'YYYY-MM-DD HH:MM'，当前：{dt_str!r}")
            return DateTrigger(run_date=dt, timezone="Asia/Shanghai")  # 创建一次性触发器

        else:
            # 未识别的格式，抛出 ValueError 并给出支持的格式列表
            raise ValueError(
                f"未识别的 schedule 格式：{schedule!r}。\n"
                "支持：'cron: 0 8 * * *' / 'interval: 600' / 'once: 2026-04-01 09:00'"
            )


# ── 全局单例 ──────────────────────────────────────────────────────────────────

cron_manager = CronManager()   # 全局 CronManager 实例，server.py 启动时调用 start()
