"""
core/skill_watcher.py — Skill 文件监听器（Upgrade 07 #23）
原理：
  1. 用 watchdog 库监听所有 skills_dirs 目录下的文件变化
  2. 收到 SKILL.md 或 tools.py 的创建/修改/删除事件时，加 250ms 防抖
  3. 防抖结束后调用 skill_loader.reload()，并通过 callback 通知外部（推 WebSocket event 帧）

为什么需要防抖（debounce）？
  编辑器保存文件时会触发多次 inotify 事件（临时文件写入 → 重命名 → 删除临时文件）。
  没有防抖会在 1 秒内触发 3~5 次 reload，非常浪费资源。250ms 后只触发一次。

为什么用 watchdog？
  它封装了 macOS FSEvents / Linux inotify / Windows ReadDirectoryChangesW，
  跨平台监听文件变化，比轮询 os.stat 更高效、延迟更低。
"""

import asyncio                                              # Python 异步库，用于事件循环调度和协程
import logging                                              # 标准日志模块
import os                                                   # 路径操作（判断目录是否存在、提取文件名）
from typing import Callable, Optional                       # 类型注解

from watchdog.observers import Observer                     # 跨平台文件系统事件监听器（自动选后端）
from watchdog.events import FileSystemEventHandler, FileSystemEvent  # 事件处理基类和事件对象

logger = logging.getLogger(__name__)  # 获取当前模块的 logger

# 关注的文件名：只有这些文件变化才触发 reload（SKILL.md 和 tools.py 是 Skill 的核心文件）
_WATCH_FILENAMES = {"SKILL.md", "tools.py"}


class _SkillChangeHandler(FileSystemEventHandler):
    """
    watchdog 事件处理器：收到文件变化时调用防抖逻辑。
    继承 FileSystemEventHandler 后，只需重写 on_any_event 方法。
    """

    def __init__(self, debounce_callback: Callable):
        """
        :param debounce_callback: 防抖后调用的函数（同步，由 SkillWatcher 通过 call_soon_threadsafe 调用）
        """
        super().__init__()                              # 调用父类构造方法
        self._callback = debounce_callback              # 保存防抖回调函数引用

    def on_any_event(self, event: FileSystemEvent) -> None:
        """
        任何文件系统事件都会触发此方法（创建、修改、删除、移动）。
        只关心 SKILL.md 和 tools.py 的变化，其他文件忽略。
        注意：此方法在 watchdog 后台线程中执行，不是 asyncio 线程。
        """
        if event.is_directory:                          # 目录事件不关心，只关心文件变化
            return
        filename = os.path.basename(event.src_path)     # 提取变化文件的文件名
        if filename not in _WATCH_FILENAMES:            # 不在关注列表（不是 SKILL.md 或 tools.py），跳过
            return
        logger.debug(f"[SkillWatcher] 检测到变化：{event.src_path} ({event.event_type})")
        self._callback()                                # 通知防抖计时器重置


class SkillWatcher:
    """
    Skill 文件监听器主类。
    在 FastAPI lifespan 里启动（startup），进程退出时停止（shutdown）。
    """

    def __init__(
        self,
        skills_dirs: list[str],
        on_reload: Callable,                            # 热加载完成后的异步回调（通知前端）
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ):
        """
        :param skills_dirs:  要监听的 Skill 目录列表
        :param on_reload:    reload 完成后调用的异步回调（推 WebSocket event 帧）
        :param loop:         事件循环（不传则用当前运行的事件循环）
        """
        # 只保留实际存在的目录，避免 watchdog 监听不存在路径报错
        self._skills_dirs = [d for d in skills_dirs if os.path.isdir(d)]
        self._on_reload = on_reload                     # reload 完成后的通知函数（async）
        self._loop = loop                               # asyncio 事件循环引用
        self._observer = Observer()                     # watchdog 观察者（内部启独立线程监听）
        self._debounce_handle: Optional[asyncio.TimerHandle] = None  # 防抖定时器句柄（用于取消）
        self._debounce_seconds = 0.25                   # 防抖时间：250ms（平衡响应速度和避免重复 reload）

    def start(self) -> None:
        """
        启动文件监听，监听所有 skills_dirs 目录。
        在 FastAPI lifespan startup 阶段调用。
        """
        # 如果没有传入 loop，尝试获取当前运行的事件循环
        if self._loop is None:
            self._loop = asyncio.get_running_loop()     # 获取当前运行的 asyncio 事件循环

        handler = _SkillChangeHandler(self._schedule_reload)  # 创建事件处理器，传入防抖调度函数
        for skills_dir in self._skills_dirs:
            self._observer.schedule(
                handler,
                path=skills_dir,
                recursive=True,                         # recursive=True 监听子目录（含 weather/ 等 Skill 子目录）
            )
            logger.info(f"[SkillWatcher] 开始监听目录：{skills_dir}")
        self._observer.start()                          # 启动后台监听线程（watchdog 用独立线程执行）

    def stop(self) -> None:
        """
        停止监听。在 FastAPI lifespan shutdown 阶段调用。
        """
        self._observer.stop()                           # 通知监听线程停止
        self._observer.join()                           # 等待监听线程结束，避免资源泄漏
        logger.info("[SkillWatcher] 已停止")

    def _schedule_reload(self) -> None:
        """
        在 asyncio 事件循环里调度防抖定时器。
        watchdog 事件来自后台线程，需要 call_soon_threadsafe 把回调投递到主循环。
        为什么用 call_soon_threadsafe？
          因为 asyncio 的事件循环不是线程安全的，从其他线程直接操作会导致竞争条件。
          call_soon_threadsafe 是唯一安全的跨线程投递方式。
        """
        self._loop.call_soon_threadsafe(self._reset_debounce)  # 线程安全地投递到 asyncio 主循环

    def _reset_debounce(self) -> None:
        """
        重置防抖定时器：取消旧定时器，重新计时 250ms。
        在 250ms 内如果又有文件变化，会再次重置（保证只在「最后一次变化」后触发）。
        此方法在 asyncio 事件循环线程中执行（由 call_soon_threadsafe 投递）。
        """
        if self._debounce_handle is not None:
            self._debounce_handle.cancel()              # 取消上一个定时器，重新计时
        # call_later：在 250ms 后调用 _trigger_reload，如果中间又有变化会再次取消重设
        self._debounce_handle = self._loop.call_later(
            self._debounce_seconds,
            self._trigger_reload,                       # 250ms 后执行实际 reload
        )

    def _trigger_reload(self) -> None:
        """
        防抖结束后调用：在事件循环中创建 _do_reload 协程任务。
        此方法在事件循环线程中运行（由 call_later 调度），可以安全地 create_task。
        """
        self._loop.create_task(self._do_reload())       # 创建异步任务执行实际 reload

    async def _do_reload(self) -> None:
        """
        实际执行热加载，并调用 on_reload 通知前端。
        此方法在 asyncio 主循环中运行，可以安全地 await 异步操作。
        """
        logger.info("[SkillWatcher] 触发热加载...")
        try:
            await self._on_reload()                     # on_reload 负责 skill_loader.reload() + 推 event 帧
        except Exception as e:
            logger.error(f"[SkillWatcher] 热加载回调执行失败：{e}")  # 捕获异常防止 task 静默失败
