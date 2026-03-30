"""
daemon/__init__.py — 守护进程模块

Step 63：为 my_openclaw 添加守护进程能力
支持 macOS (launchd) / Linux (systemd) / Windows (Task Scheduler)
"""

from daemon.daemon_manager import (
    get_platform_manager,   # 获取当前平台的守护进程管理器
    install,                 # 安装守护进程
    uninstall,               # 卸载守护进程
    status,                  # 查询运行状态
    show_logs,               # 打印日志
)

__all__ = [
    "get_platform_manager",
    "install",
    "uninstall",
    "status",
    "show_logs",
]
