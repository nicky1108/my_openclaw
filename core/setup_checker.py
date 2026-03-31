"""
setup_checker.py — 初始化配置检查器

判断 my_openclaw 是否已完成初始配置：
  1. config.json 存在
  2. api_key 字段非空（或对应的环境变量已设置）
  3. 数据目录存在

未完成时，Gateway 向 Web UI 报告 setup_required=true，
触发显示安装向导。
"""

import json                                # JSON 解析，用于读取配置文件
import os                                  # 操作系统接口，用于读取环境变量
from pathlib import Path                   # 路径处理


def is_setup_complete(config_path: str = "config.json") -> bool:
    """
    检查是否已完成初始配置。
    
    返回：
        True 表示可以正常运行，False 表示需要引导用户完成配置。
    """
    config_file = Path(config_path)        # 转换为 Path 对象
    if not config_file.exists():           # 配置文件不存在
        return False                       # 没有配置文件，需要向导

    try:
        config = json.loads(config_file.read_text(encoding="utf-8"))  # 解析 JSON
    except Exception:
        return False                       # 配置文件格式错误，需要向导

    # 检查 LLM 配置是否存在（config.llm.primary 是必须的）
    llm_config = config.get("llm", {})     # 获取 llm 配置段
    primary = llm_config.get("primary", {})  # 获取主模型配置

    if not primary:
        return False                       # 没有主模型配置，需要向导

    # 检查 API Key：优先级 api_keys > api_key_env > api_key
    api_key = ""
    # 优先级 1：api_keys 列表（直接配置的 key）
    api_keys = primary.get("api_keys", [])
    if api_keys and isinstance(api_keys, list):
        for k in api_keys:
            if k:
                api_key = k
                break
    # 优先级 2：api_key_env 环境变量
    if not api_key:
        api_key_env = primary.get("api_key_env", "")
        api_key = os.environ.get(api_key_env, "") if api_key_env else ""
    # 优先级 3：直接 api_key 字段
    if not api_key:
        api_key = primary.get("api_key", "")

    if not api_key or api_key.startswith("YOUR_"):
        # api_key 为空或仍是占位符，需要用户填写
        return False

    return True                            # 配置完整，可以正常运行


def get_setup_status(config_path: str = "config.json") -> dict:
    """
    返回配置状态的详细信息，供安装向导分步显示。
    
    返回字典包含各项检查状态和总体完成状态。
    """
    config_file = Path(config_path)        # 转换为 Path 对象
    config = {}                            # 默认空配置
    if config_file.exists():
        try:
            config = json.loads(config_file.read_text(encoding="utf-8"))  # 解析配置
        except Exception:
            pass                           # 解析失败时使用空字典

    # 检查 LLM API Key：优先级 api_keys > api_key_env > api_key
    llm_config = config.get("llm", {})       # 获取 llm 配置段
    primary = llm_config.get("primary", {})  # 获取主模型配置
    api_key = ""
    # 优先级 1：api_keys 列表（直接配置的 key）
    api_keys = primary.get("api_keys", [])
    if api_keys and isinstance(api_keys, list):
        for k in api_keys:
            if k:
                api_key = k
                break
    # 优先级 2：api_key_env 环境变量
    if not api_key:
        api_key_env = primary.get("api_key_env", "")
        api_key = os.environ.get(api_key_env, "") if api_key_env else ""
    # 优先级 3：直接 api_key 字段
    if not api_key:
        api_key = primary.get("api_key", "")

    return {
        "config_exists": config_file.exists(),                      # 配置文件是否存在
        "api_key_set": bool(api_key) and not api_key.startswith("YOUR_"),  # API Key 是否已配置
        "sessions_dir": Path("sessions").exists(),                  # sessions 目录是否存在
        "memory_dir": Path("memory").exists(),                      # memory 目录是否存在
        "skills_dir": Path("skills").exists(),                      # skills 目录是否存在
        "setup_complete": is_setup_complete(config_path),           # 总体配置是否完成
    }
