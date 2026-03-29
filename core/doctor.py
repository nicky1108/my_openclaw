"""
doctor.py — 健康检查模块

检查 my_openclaw 的运行环境是否满足要求：
  1. 配置文件存在且格式正确
  2. 必要 Python 依赖已安装
  3. API Key 已配置（不验证有效性，只检查非空）
  4. 数据目录存在（sessions / memory / skills）
  5. Gateway 端口未被占用

输出检查报告，按 ✅ 通过 / ⚠️ 警告 / ❌ 失败 分级显示。
"""

import os                                  # 操作系统接口，用于环境变量读取
import json                                # JSON 解析，用于检查配置文件格式
import socket                              # 网络套接字，用于检查端口占用
import importlib                           # 动态导入模块，用于检查依赖是否安装
import logging                             # 日志模块
from pathlib import Path                   # 路径处理
from typing import List, Tuple             # 类型注解

logger = logging.getLogger(__name__)       # 获取当前模块的 logger

# 必须安装的 Python 依赖包（缺失时阻止运行）
REQUIRED_PACKAGES = [
    "openai",          # OpenAI API 客户端（本项目主要使用）
    "httpx",           # 异步 HTTP 客户端
    "aiofiles",        # 异步文件 I/O
    "websockets",      # WebSocket 服务端
    "yaml",            # YAML 解析（PyYAML）
    "fastapi",         # Web 框架
    "uvicorn",         # ASGI 服务器
    "apscheduler",     # 定时任务调度器
]

# 可选依赖（缺失时显示警告，不阻止运行）
OPTIONAL_PACKAGES = [
    "chromadb",              # 向量数据库（Upgrade 14 可选）
    "sentence_transformers", # 嵌入模型（Upgrade 14 可选）
    "watchfiles",            # 文件监听（Upgrade 07 可选）
    "telegram",              # Telegram 客户端（可选渠道）
]


def run_doctor(config_path: str = "config.json") -> bool:
    """
    执行完整健康检查，打印报告。
    
    参数：
        config_path: 配置文件路径，默认 config.json
    
    返回：
        True 表示全部通过（或只有警告），False 表示有严重问题
    """
    print("🩺 my_openclaw 健康检查\n" + "=" * 40)  # 打印标题

    checks: List[Tuple[str, str, str]] = []  # 存储检查结果：(状态, 项目, 说明)

    # ── 1. 检查配置文件 ─────────────────────────────────────────────
    config_file = Path(config_path)              # 转换为 Path 对象
    if not config_file.exists():                 # 配置文件不存在
        checks.append(("❌", "配置文件", f"{config_path} 不存在"))
        config = {}                              # 空配置，后续检查会跳过
    else:
        try:
            config = json.loads(config_file.read_text(encoding="utf-8"))  # 解析 JSON
            checks.append(("✅", "配置文件", f"{config_path} 格式正确"))
        except json.JSONDecodeError as e:
            checks.append(("❌", "配置文件", f"JSON 格式错误: {e}"))
            config = {}                          # 解析失败，使用空配置

    # ── 2. 检查 API Key（只检查非空，不验证有效性）─────────────────────
    # 优先从 config.json 读取，其次从环境变量读取
    api_key = config.get("api_key") or os.environ.get("OPENAI_API_KEY", "")
    if api_key:
        # API Key 存在，脱敏显示前 8 位（保护隐私）
        masked = api_key[:8] + "..." if len(api_key) > 8 else "***"
        checks.append(("✅", "API Key", f"已配置（{masked}）"))
    else:
        checks.append(("❌", "API Key", "未配置（需设置 config.api_key 或 OPENAI_API_KEY 环境变量）"))

    # ── 3. 检查必要 Python 依赖 ───────────────────────────────────────
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.import_module(pkg)         # 尝试导入模块
            checks.append(("✅", f"依赖 {pkg}", "已安装"))
        except ImportError:
            checks.append(("❌", f"依赖 {pkg}", f"未安装（pip install {pkg}）"))

    # ── 4. 检查可选依赖 ───────────────────────────────────────────────
    for pkg in OPTIONAL_PACKAGES:
        try:
            importlib.import_module(pkg)         # 尝试导入模块
            checks.append(("✅", f"可选 {pkg}", "已安装"))
        except ImportError:
            checks.append(("⚠️", f"可选 {pkg}", "未安装（某些功能不可用）"))

    # ── 5. 检查数据目录 ───────────────────────────────────────────────
    for dir_name in ["sessions", "memory", "skills"]:
        p = Path(dir_name)                       # 构建目录路径
        if p.exists():
            checks.append(("✅", f"目录 {dir_name}/", "存在"))
        else:
            # 目录不存在属于警告，不阻止运行（首次启动时自动创建）
            checks.append(("⚠️", f"目录 {dir_name}/", "不存在（首次启动时自动创建）"))

    # ── 6. 检查 Gateway 端口 ───────────────────────────────────────────
    port = config.get("gateway", {}).get("port", 8765)  # 从配置读取端口，默认 8765
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)  # 创建 TCP 套接字
    sock.settimeout(1)                          # 设置超时 1 秒
    result = sock.connect_ex(("localhost", port))  # 尝试连接端口（非阻塞）
    sock.close()                                # 关闭套接字
    if result == 0:
        # 端口被占用，可能 Gateway 正在运行
        checks.append(("⚠️", f"端口 {port}", "已被占用（Gateway 可能正在运行，或端口冲突）"))
    else:
        checks.append(("✅", f"端口 {port}", "可用"))

    # ── 打印检查报告 ─────────────────────────────────────────────────
    has_error = False                           # 是否有严重错误
    for status, item, note in checks:
        print(f"  {status} {item}: {note}")     # 打印每项检查结果
        if status == "❌":
            has_error = True                    # 标记有严重错误

    print("\n" + "=" * 40)                      # 打印分隔线
    if has_error:
        print("❌ 发现问题，请根据上述提示修复后重试")
        return False
    else:
        print("✅ 检查通过，可以启动 my_openclaw")
        return True
