"""
daemon/platforms/__init__.py — 平台特定守护进程实现

Step 63：各平台的守护进程管理器
- launchd.py: macOS (launchd)
- systemd.py: Linux (systemd)
- winschtask.py: Windows (Task Scheduler)
"""

from daemon.platforms.launchd import LaunchdManager
from daemon.platforms.systemd import SystemdManager
from daemon.platforms.winschtask import WinSchTaskManager

__all__ = [
    "LaunchdManager",
    "SystemdManager",
    "WinSchTaskManager",
]
