"""
core/key_manager.py — API Key 密钥链管理
职责：
  统一封装系统密钥链（macOS Keychain / Linux Secret Service / Windows Credential Locker）
  的 API Key 存储与读取，避免 Key 明文存在 .env 文件中。

设计来源：参考 OpenClaw secret-manager.ts，使用 Python keyring 库作为跨平台密钥链适配器。

接口：
  set_api_key(provider, key)  — 将 API Key 存入系统密钥链
  get_api_key(provider)       — 从密钥链读取，如不存在则 fallback 到环境变量
  delete_api_key(provider)    — 从密钥链删除

provider 示例：
  "openai"    对应环境变量 OPENAI_API_KEY
  "anthropic" 对应环境变量 ANTHROPIC_API_KEY
  "ollama"    本地模型，通常不需要 Key

使用方法（命令行设置 Key）：
  python -c "from core.key_manager import set_api_key; set_api_key('openai', 'sk-xxx')"
  之后 .env 中的 OPENAI_API_KEY 就可以删掉了。
"""

import os  # 标准库：读取环境变量，作为密钥链不可用时的 fallback

# keyring 是可选依赖：如果没装，降级到纯环境变量模式，不报错
try:
    import keyring                       # 系统密钥链适配器（pip install keyring）
    _KEYRING_AVAILABLE = True            # 标记：keyring 可用
except ImportError:
    _KEYRING_AVAILABLE = False           # keyring 不存在，降级到环境变量模式

# 密钥链的服务名（namespace）：用来区分这是 my_openclaw 项目的 Key，不和其他应用冲突
_SERVICE_NAME = "my_openclaw"

# 各 provider 对应的环境变量名（fallback 用）
_ENV_VAR_MAP: dict[str, str] = {
    "openai":    "OPENAI_API_KEY",      # OpenAI 的 API Key
    "anthropic": "ANTHROPIC_API_KEY",   # Anthropic（Claude）的 API Key
    "ollama":    "",                    # Ollama 本地运行，不需要 Key
}


def set_api_key(provider: str, api_key: str) -> bool:
    """
    将 API Key 存入系统密钥链。
    - provider：provider 名称（openai / anthropic / ollama）
    - api_key：要存储的 Key 字符串
    - 返回 True 表示成功，False 表示 keyring 不可用（Key 未存入）
    - 存入后，原 .env 中对应的环境变量可以删掉（但保留也不影响，get_api_key 优先读密钥链）
    """
    if not _KEYRING_AVAILABLE:
        # keyring 未安装：打印提示，要求用户手动 pip install keyring
        print(f"[key_manager] keyring 未安装，无法存储到密钥链。请运行：pip install keyring")
        return False  # 返回 False 表示存储失败

    keyring.set_password(_SERVICE_NAME, provider, api_key)  # 把 Key 存入系统密钥链
    print(f"[key_manager] {provider} API Key 已安全存储到系统密钥链")
    return True  # 存储成功


def get_api_key(provider: str) -> str:
    """
    读取指定 provider 的 API Key。
    优先级：系统密钥链 > 环境变量 > 空字符串
    - 优先读密钥链：Key 不会出现在进程环境变量里，更安全
    - Fallback 到环境变量：兼容旧的 .env 用法，不强制迁移
    - 最终 fallback 到空字符串：让上游代码决定如何处理「没有 Key」的情况
    """
    if _KEYRING_AVAILABLE:
        # 尝试从密钥链读取
        key = keyring.get_password(_SERVICE_NAME, provider)  # 读取系统密钥链中的 Key
        if key:
            return key  # 密钥链有值，直接返回，不继续查环境变量

    # Fallback：从环境变量读取
    env_var = _ENV_VAR_MAP.get(provider, "")         # 查 provider 对应的环境变量名
    if env_var:
        return os.getenv(env_var, "")                # 从环境变量读取，不存在则返回空字符串

    return ""  # 所有来源都没有，返回空字符串（上游 LLMClient 会处理这种情况）


def delete_api_key(provider: str) -> bool:
    """
    从系统密钥链删除指定 provider 的 API Key。
    用于轮换 Key 前先清除旧 Key，或撤销授权。
    """
    if not _KEYRING_AVAILABLE:
        print(f"[key_manager] keyring 未安装，无法操作密钥链")
        return False  # keyring 不可用，删除失败

    try:
        keyring.delete_password(_SERVICE_NAME, provider)  # 从密钥链删除 Key
        print(f"[key_manager] {provider} API Key 已从密钥链删除")
        return True  # 删除成功
    except keyring.errors.PasswordDeleteError:
        # 如果该 Key 不存在，keyring 会抛异常，捕获后静默忽略
        print(f"[key_manager] {provider} Key 不存在于密钥链，无需删除")
        return False  # Key 不存在，返回 False（非致命错误）
