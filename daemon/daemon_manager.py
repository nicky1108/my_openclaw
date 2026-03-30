"""
daemon/daemon_manager.py — 统一 Daemon 管理器

Step 63：根据当前平台自动选择对应的守护进程实现
支持：macOS (launchd) / Linux (systemd) / Windows (Task Scheduler)
"""

import sys                                    # 用于获取 Python 解释器路径
import platform                               # 用于检测操作系统类型
import logging                                # 日志模块

logger = logging.getLogger(__name__)          # 获取当前模块的 logger


def get_platform_manager():
    """
    根据当前平台返回对应的 Daemon 管理器。
    
    返回：
        LaunchdManager / SystemdManager / WinSchTaskManager 实例
    
    抛出：
        RuntimeError: 不支持的平台
    """
    system = platform.system()                # 获取操作系统名称（Darwin/Linux/Windows）
    
    if system == "Darwin":
        # macOS 使用 launchd
        from daemon.platforms.launchd import LaunchdManager
        return LaunchdManager()
    
    elif system == "Linux":
        # Linux 使用 systemd
        from daemon.platforms.systemd import SystemdManager
        return SystemdManager()
    
    elif system == "Windows":
        # Windows 使用 Task Scheduler
        from daemon.platforms.winschtask import WinSchTaskManager
        return WinSchTaskManager()
    
    else:
        # 不支持的平台
        raise RuntimeError(f"不支持的平台: {system}（仅支持 macOS/Linux/Windows）")


def install():
    """
    安装守护进程（开机自启 + 自动重启）。
    
    安装后 Agent 会以后台服务方式运行：
    - 开机自动启动
    - 崩溃后自动重启
    - 日志写入固定文件
    """
    manager = get_platform_manager()          # 获取当前平台管理器
    manager.install()                          # 执行安装
    print(f"✅ 守护进程安装成功（{platform.system()}）")
    print(f"   日志位置: {manager.get_log_path()}")


def uninstall():
    """卸载守护进程。"""
    manager = get_platform_manager()          # 获取当前平台管理器
    manager.uninstall()                        # 执行卸载
    print("✅ 守护进程已卸载")


def status() -> dict:
    """
    查询守护进程运行状态。
    
    返回：
        dict 包含 running、platform、detail 等字段
    """
    manager = get_platform_manager()          # 获取当前平台管理器
    return manager.status()                    # 返回状态信息


def show_logs(lines: int = 50):
    """
    打印最近的日志。
    
    参数：
        lines: 显示的行数，默认 50 行
    """
    manager = get_platform_manager()          # 获取当前平台管理器
    manager.show_logs(lines)                   # 打印日志
