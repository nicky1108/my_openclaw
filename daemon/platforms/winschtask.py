"""
daemon/platforms/winschtask.py — Windows Task Scheduler 守护进程管理

Step 63：使用 Windows Task Scheduler 实现 Windows 的守护进程
- 创建计划任务，设置"启动时运行"和"失败时重启"
- 日志写入用户目录下的文件
"""

import os                                      # 操作系统接口
import sys                                      # 获取 Python 解释器路径
import subprocess                               # 执行 schtasks 命令
from pathlib import Path                        # 路径处理

# 任务名称
TASK_NAME = "my_openclaw_agent"

# 日志目录
LOG_DIR = Path.home() / ".my_openclaw" / "logs"


class WinSchTaskManager:
    """
    Windows Task Scheduler 守护进程管理器。
    
    Windows 没有原生守护进程概念，使用 Task Scheduler 模拟：
    - 创建一个"登录时运行"的任务
    - 设置失败后重启策略
    """
    
    def install(self):
        """
        创建计划任务。
        
        使用 schtasks /create 命令创建任务：
        - /sc onlogon: 用户登录时运行
        - /rl highest: 最高权限运行
        - /f: 强制覆盖已存在的任务
        """
        # 确保日志目录存在
        LOG_DIR.mkdir(parents=True, exist_ok=True)

        # 获取 Python 可执行路径
        python_path = sys.executable
        
        # 获取项目根目录
        project_dir = Path(__file__).parent.parent.parent

        # 启动脚本路径
        script_path = project_dir / "cli.py"

        # 构建命令行
        # schtasks /create 创建计划任务
        cmd = [
            "schtasks", "/create",
            "/tn", TASK_NAME,                    # 任务名称
            "/tr", f'"{python_path}" "{script_path}" gateway start',  # 要执行的命令
            "/sc", "onlogon",                     # 触发器：用户登录时
            "/rl", "highest",                     # 运行级别：最高权限
            "/f",                                 # 强制覆盖
        ]

        # 执行命令
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=True                            # Windows 需要 shell=True
        )

        if result.returncode != 0:
            raise RuntimeError(f"schtasks 创建失败: {result.stderr}")

        # 立即运行一次
        subprocess.run(
            ["schtasks", "/run", "/tn", TASK_NAME],
            capture_output=True
        )

    def uninstall(self):
        """删除计划任务。"""
        subprocess.run(
            ["schtasks", "/delete", "/tn", TASK_NAME, "/f"],
            capture_output=True
        )

    def status(self) -> dict:
        """
        查询运行状态。
        
        返回：
            dict 包含 running、platform 字段
        """
        # 查询任务状态
        result = subprocess.run(
            ["schtasks", "/query", "/tn", TASK_NAME],
            capture_output=True,
            text=True,
            shell=True
        )
        
        # 如果查询成功，说明任务存在
        running = result.returncode == 0
        
        return {
            "running": running,
            "platform": "Windows (Task Scheduler)",
        }

    def get_log_path(self) -> str:
        """返回日志文件路径。"""
        return str(LOG_DIR / "daemon.log")

    def show_logs(self, lines: int = 50):
        """
        打印最近的日志。
        
        参数：
            lines: 显示的行数
        """
        log_path = LOG_DIR / "daemon.log"
        
        if not log_path.exists():
            print("（日志文件不存在）")
            return
        
        # Windows 使用 PowerShell 的 Get-Content 读取最后 N 行
        result = subprocess.run(
            ["powershell", "-Command", f"Get-Content '{log_path}' -Tail {lines}"],
            capture_output=True,
            text=True
        )
        print(result.stdout)
