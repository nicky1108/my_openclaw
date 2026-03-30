"""
core/config_loader.py — 配置文件加载器
职责：
  1. 读取 config.json，返回结构化配置
  2. 根据环境变量 OPENCLAW_PROFILE（dev/prod）决定命令白名单范围
  3. 运行时支持 trust_add(command) 追加信任命令（只在当前进程内有效，重启归零）

设计说明：
  - 用单例模式（模块级变量）保存已加载配置，避免每次都重新读磁盘
  - OPENCLAW_PROFILE 默认是 prod（最小权限原则），dev 要显式开启
  - trust_add 追加的命令不写回 config.json，保持文件是"持久化声明"，运行时是"动态扩展"
"""

import json   # 标准库：解析 config.json 文件内容
import os      # 标准库：读取环境变量 OPENCLAW_PROFILE
from pathlib import Path  # 标准库：跨平台路径处理，用于定位 config.json 文件

# ── 单例状态 ──────────────────────────────────────────────────────────────────
# 模块首次被 import 时加载配置，之后所有调用共享同一份
_config: dict = {}               # 原始 config.json 内容（dict）
_safe_commands: set[str] = set() # 当前运行时生效的白名单命令集合
_profile: str = "prod"           # 当前 profile（dev / prod），默认 prod


def load_config(config_path: str | None = None) -> dict:
    """
    加载 config.json 并初始化全局配置状态。
    - config_path 为 None 时，自动在当前目录 / 项目根目录查找 config.json
    - 调用多次幂等：如果 _config 已有内容，直接返回（不重复读磁盘）
    - 返回完整的原始 config dict（调用方可进一步读取任意字段）
    """
    global _config, _safe_commands, _profile  # 声明要修改模块级全局变量

    if _config:
        return _config  # 已加载过，直接返回，避免重复 I/O

    # 确定配置文件路径：优先传入的参数，其次当前目录下的 config.json
    if config_path is None:
        config_path = str(Path(__file__).parent.parent / "config.json")  # 向上一级（项目根）找 config.json

    if not Path(config_path).exists():
        # config.json 不存在时，用内置默认值，不报错（降级策略）
        _config = _default_config()
    else:
        with open(config_path, "r", encoding="utf-8") as f:
            _config = json.load(f)  # 读取并解析 JSON 文件为 dict

    # 读取环境变量 OPENCLAW_PROFILE，决定白名单范围（默认 prod = 最小权限）
    _profile = os.getenv("OPENCLAW_PROFILE", "prod").lower()

    # 基础白名单：来自 config.json 的 safe_commands 字段
    base_cmds = set(_config.get("safe_commands", _default_config()["safe_commands"]))

    if _profile == "dev":
        # dev profile：把 dev_extra_commands 也追加进白名单（方便开发调试）
        extra = set(_config.get("dev_extra_commands", []))
        _safe_commands = base_cmds | extra  # 合并两个集合
    else:
        # prod profile：严格只用 safe_commands（最小权限原则）
        _safe_commands = base_cmds

    return _config  # 返回完整配置 dict


def get_safe_commands() -> set[str]:
    """
    返回当前生效的命令白名单集合。
    外部模块（shell_runner.py 等）统一调用这个函数，不再硬编码 SAFE_COMMANDS。
    """
    if not _config:
        load_config()   # 首次调用自动初始化（懒加载）
    return _safe_commands  # 返回运行时白名单集合（包含 trust_add 追加的命令）


def trust_add(command: str) -> None:
    """
    运行时追加信任命令。
    - 只在当前进程内有效，不写回 config.json
    - 设计意图：Agent 通过工具调用 trust_add("git")，立刻生效，重启后归零（需要再次信任）
    - 这是有意设计：运行时的临时授权不应永久改变配置文件（最小权限原则）
    """
    if not _config:
        load_config()   # 确保已初始化
    _safe_commands.add(command.strip())  # 把命令加入运行时白名单集合（strip 去除首尾空白）


def invalidate_cache() -> None:
    """
    清除 config 缓存，下次调用 load_config() 时重新读取文件。
    用于配置热重载场景（如 WebUI 切换主模型后需要重新加载配置）。
    """
    global _config
    _config = {}


def get_profile() -> str:
    """返回当前 profile（dev / prod）"""
    if not _config:
        load_config()  # 确保已初始化
    return _profile  # 返回当前环境 profile 字符串


def get_allowed_origins() -> list[str]:
    """返回 CORS 白名单域名列表，供 server.py 的 CORSMiddleware 使用"""
    if not _config:
        load_config()  # 确保已初始化
    # 从配置中读取，不存在时返回默认值（只允许 localhost）
    return _config.get("allowed_origins", ["http://localhost:3000", "http://127.0.0.1:3000"])


def get_default_provider() -> str:
    """返回默认 LLM provider 名称（openai / anthropic / ollama）"""
    if not _config:
        load_config()  # 确保已初始化
    return _config.get("default_provider", "openai")  # 默认使用 openai


def _default_config() -> dict:
    """内置默认配置，config.json 不存在时兜底，保证系统能正常启动"""
    return {
        "safe_commands": [
            "ls", "pwd", "cat", "head", "tail", "wc", "find", "grep", "echo",
            "cut", "uniq", "tr", "sort", "awk", "sed", "python", "python3",
            "date", "whoami", "uname", "df", "du", "env"
        ],
        "dev_extra_commands": ["git", "pip", "npm", "node", "make"],
        "allowed_origins": ["http://localhost:3000", "http://127.0.0.1:3000"],
        "default_provider": "openai"
    }
