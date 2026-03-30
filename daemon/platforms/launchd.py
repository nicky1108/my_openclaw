"""
daemon/platforms/launchd.py — macOS launchd 守护进程管理

Step 63：使用 launchd 实现 macOS 的守护进程
- 生成 ~/Library/LaunchAgents/com.myopenclaw.agent.plist
- 支持 RunAtLoad（加载时运行）+ KeepAlive（崩溃重启）
"""

import os                                      # 操作系统接口
import sys                                      # 获取 Python 解释器路径
import subprocess                               # 执行 launchctl 命令
from pathlib import Path                        # 路径处理

# launchd 服务标识符（反向域名格式）
LABEL = "com.myopenclaw.agent"

# plist 文件存放目录（用户级 LaunchAgents）
PLIST_DIR = Path.home() / "Library" / "LaunchAgents"

# plist 文件完整路径
PLIST_PATH = PLIST_DIR / f"{LABEL}.plist"

# 日志目录
LOG_DIR = Path.home() / ".my_openclaw" / "logs"


class LaunchdManager:
    """
    macOS launchd 守护进程管理器。
    
    launchd 是 macOS 原生的服务管理框架，支持：
    - RunAtLoad: 加载时立即启动
    - KeepAlive: 崩溃后自动重启
    - 日志重定向到文件
    """
    
    def install(self):
        """
        生成 plist 文件并加载到 launchd。
        
        plist 是 launchd 的配置文件（XML 格式），
        定义了服务的启动命令、工作目录、日志位置等。
        """
        # 确保日志目录存在
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        # 确保 LaunchAgents 目录存在
        PLIST_DIR.mkdir(parents=True, exist_ok=True)

        # 获取 Python 可执行路径（当前运行的 Python）
        python_path = sys.executable
        
        # 获取项目根目录（daemon/platforms/ 的上级的上级）
        project_dir = Path(__file__).parent.parent.parent

        # 生成 plist 配置内容
        # 使用 f-string 嵌入路径和配置
        plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <!-- 服务标识符（唯一） -->
    <key>Label</key>
    <string>{LABEL}</string>

    <!-- 启动命令 -->
    <key>ProgramArguments</key>
    <array>
        <string>{python_path}</string>         <!-- Python 解释器 -->
        <string>cli.py</string>                 <!-- 脚本文件 -->
        <string>gateway</string>                <!-- 子命令 -->
        <string>start</string>                  <!-- 子命令参数 -->
    </array>

    <!-- 工作目录 -->
    <key>WorkingDirectory</key>
    <string>{project_dir}</string>

    <!-- 加载时立即启动 -->
    <key>RunAtLoad</key>
    <true/>

    <!-- 崩溃后自动重启 -->
    <key>KeepAlive</key>
    <true/>

    <!-- 重启间隔（防止频繁崩溃时疯狂重启） -->
    <key>ThrottleInterval</key>
    <integer>30</integer>

    <!-- 标准输出日志文件 -->
    <key>StandardOutPath</key>
    <string>{LOG_DIR}/daemon.log</string>

    <!-- 标准错误日志文件 -->
    <key>StandardErrorPath</key>
    <string>{LOG_DIR}/daemon_error.log</string>
</dict>
</plist>
"""
        # 如果 plist 已存在，先卸载旧版本
        if PLIST_PATH.exists():
            self.uninstall()

        # 写入 plist 文件
        PLIST_PATH.write_text(plist_content)

        # 加载到 launchd（注册并启动服务）
        result = subprocess.run(
            ["launchctl", "load", str(PLIST_PATH)],  # launchctl load 命令
            capture_output=True,                      # 捕获输出
            text=True                                 # 文本模式
        )
        
        # 检查是否加载成功
        if result.returncode != 0:
            raise RuntimeError(f"launchctl load 失败: {result.stderr}")

    def uninstall(self):
        """卸载 launchd 守护进程。"""
        if PLIST_PATH.exists():
            # 先停止并卸载服务
            subprocess.run(
                ["launchctl", "unload", str(PLIST_PATH)],
                capture_output=True
            )
            # 删除 plist 文件
            PLIST_PATH.unlink()

    def status(self) -> dict:
        """
        查询运行状态。
        
        返回：
            dict 包含 running、platform、plist、detail 字段
        """
        # launchctl list <label> 会返回服务信息（如果运行中）
        result = subprocess.run(
            ["launchctl", "list", LABEL],
            capture_output=True,
            text=True
        )
        
        # 返回码 0 表示服务存在
        running = result.returncode == 0
        
        return {
            "running": running,                       # 是否运行中
            "platform": "macOS (launchd)",            # 平台标识
            "plist": str(PLIST_PATH),                 # plist 文件路径
            "detail": result.stdout if running else result.stderr,  # 详细信息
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
        
        # 使用 tail 命令读取最后 N 行
        result = subprocess.run(
            ["tail", f"-{lines}", str(log_path)],
            capture_output=True,
            text=True
        )
        print(result.stdout)
