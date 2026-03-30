"""
daemon/platforms/systemd.py — Linux systemd 守护进程管理

Step 63：使用 systemd 实现 Linux 的守护进程
- 生成 ~/.config/systemd/user/my-openclaw.service
- 支持 Restart=always（崩溃重启）
- 使用 journalctl 查看日志
"""

import os                                      # 操作系统接口
import sys                                      # 获取 Python 解释器路径
import subprocess                               # 执行 systemctl 命令
from pathlib import Path                        # 路径处理

# systemd 服务名称
SERVICE_NAME = "my-openclaw"

# 用户级 systemd 服务文件目录
SERVICE_DIR = Path.home() / ".config" / "systemd" / "user"

# 服务文件完整路径
SERVICE_PATH = SERVICE_DIR / f"{SERVICE_NAME}.service"

# 日志目录
LOG_DIR = Path.home() / ".my_openclaw" / "logs"


class SystemdManager:
    """
    Linux systemd 守护进程管理器。
    
    systemd 是 Linux 主流的服务管理框架，支持：
    - Restart=always: 崩溃后自动重启
    - RestartSec: 重启间隔
    - journalctl: 集成日志查看
    """
    
    def install(self):
        """
        生成 service 文件并启用。
        
        service 文件是 systemd 的配置文件（INI 格式），
        定义了服务的启动命令、重启策略等。
        """
        # 确保目录存在
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        SERVICE_DIR.mkdir(parents=True, exist_ok=True)

        # 获取 Python 可执行路径
        python_path = sys.executable
        
        # 获取项目根目录
        project_dir = Path(__file__).parent.parent.parent

        # 生成 systemd service 配置内容
        service_content = f"""[Unit]
Description=my_openclaw Agent              # 服务描述
After=network.target                        # 网络启动后再启动

[Service]
Type=simple                                 # 简单类型（前台运行）
WorkingDirectory={project_dir}              # 工作目录
ExecStart={python_path} cli.py gateway start  # 启动命令
Restart=always                              # 崩溃后自动重启
RestartSec=30s                              # 重启间隔
StandardOutput=append:{LOG_DIR}/daemon.log   # 标准输出追加到日志
StandardError=append:{LOG_DIR}/daemon_error.log  # 标准错误追加到日志

[Install]
WantedBy=default.target                     # 用户登录时启动
"""
        # 写入 service 文件
        SERVICE_PATH.write_text(service_content)

        # 重新加载 systemd 配置
        subprocess.run(
            ["systemctl", "--user", "daemon-reload"],
            check=True                        # 失败时抛出异常
        )
        
        # 启用服务（开机自启）
        subprocess.run(
            ["systemctl", "--user", "enable", SERVICE_NAME],
            check=True
        )
        
        # 立即启动服务
        subprocess.run(
            ["systemctl", "--user", "start", SERVICE_NAME],
            check=True
        )

    def uninstall(self):
        """卸载 systemd 守护进程。"""
        # 停止服务
        subprocess.run(
            ["systemctl", "--user", "stop", SERVICE_NAME],
            capture_output=True
        )
        
        # 禁用服务
        subprocess.run(
            ["systemctl", "--user", "disable", SERVICE_NAME],
            capture_output=True
        )
        
        # 删除 service 文件
        if SERVICE_PATH.exists():
            SERVICE_PATH.unlink()
        
        # 重新加载配置
        subprocess.run(
            ["systemctl", "--user", "daemon-reload"],
            capture_output=True
        )

    def status(self) -> dict:
        """
        查询运行状态。
        
        返回：
            dict 包含 running、platform 字段
        """
        # systemctl is-active 返回 "active" 或 "inactive"
        result = subprocess.run(
            ["systemctl", "--user", "is-active", SERVICE_NAME],
            capture_output=True,
            text=True
        )
        
        # 判断是否运行中
        running = result.stdout.strip() == "active"
        
        return {
            "running": running,
            "platform": "Linux (systemd)",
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
        # 使用 journalctl 查看 systemd 日志
        subprocess.run([
            "journalctl",
            "--user",                        # 用户级服务
            "-u", SERVICE_NAME,              # 服务名
            "-n", str(lines),                # 显示 N 行
            "--no-pager"                     # 不分页
        ])
