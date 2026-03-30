# gateway/config_watcher.py
# Config 热重载：监听 config.json 变化，自动更新配置
# Step 65 新增：无需重启 Gateway 即可更新部分配置

import json                                       # JSON 解析模块
import logging                                    # 日志模块
import threading                                  # 线程模块，用于 debounce
from pathlib import Path                          # 路径处理
from typing import Callable, Optional             # 类型注解

logger = logging.getLogger(__name__)              # 获取当前模块的 logger


# ── 允许热更新的字段（修改这些字段不需要重启）────────────────────────────────
# 这些字段修改后可以立即生效，无需重启 Gateway
HOT_RELOAD_ALLOWED = {
    # LLM 相关
    "llm.model",                                  # 模型名称
    "llm.max_tokens",                             # 最大输出 token
    "llm.temperature",                            # 生成温度
    "llm.active_profile",                         # 当前激活的 profile

    # Agent 相关
    "agent.thinking_level",                       # Thinking 级别
    "agent.max_loop_turns",                       # 最大循环轮数
    "max_concurrent_tools",                       # 最大并发工具数

    # Memory 相关
    "memory.mmr_enabled",                         # MMR 开关
    "memory.temporal_decay_half_life_days",       # 时间衰减半衰期

    # Human Delay 相关
    "human_delay.enabled",                        # 模拟延迟开关
    "human_delay.chars_per_second",               # 每秒字符数

    # Context Window Guard 相关
    "context_window_guard.enabled",               # Guard 开关
    "context_window_guard.warn_threshold",        # 警告阈值
    "context_window_guard.compact_threshold",     # Compaction 阈值
    "context_window_guard.truncate_threshold",    # 截断阈值

    # Thinking 相关
    "thinking.enabled",                           # Thinking 开关
    "thinking.level",                             # Thinking 级别
}

# ── 需要重启才能生效的字段 ────────────────────────────────────────────────
# 这些字段修改后需要重启 Gateway 才能生效
RESTART_REQUIRED = {
    # 认证相关（安全敏感）
    "llm.api_key",                                # API Key
    "llm.api_keys",                               # API Key 列表
    "llm.api_key_env",                            # API Key 环境变量
    "llm.profiles",                               # 所有 profiles
    "llm.primary",                                # 主模型配置
    "llm.fallbacks",                              # 备用模型列表

    # 网络相关
    "gateway.port",                               # Gateway 端口
    "gateway.host",                               # Gateway 主机

    # 渠道配置
    "channels",                                   # 渠道配置

    # 数据库路径
    "database_path",                              # 数据库路径
}


class ConfigWatcher:
    """
    监听 config.json 文件变化，自动热重载允许的字段。

    使用 watchdog 库监听文件系统事件，当 config.json 被修改时，
    自动重新加载配置并通知回调函数。

    特性：
    - Debounce：防止编辑器连续写入触发多次重载
    - 错误容忍：JSON 格式错误不会崩溃
    - 可配置：通过 hot_reload.enabled 控制是否启用
    """

    def __init__(
        self,
        config_path: str,
        on_reload: Callable[[dict], None],
        on_error: Optional[Callable[[Exception], None]] = None,
    ):
        """
        初始化 Config Watcher。

        参数：
            config_path: 配置文件路径（如 "config.json"）
            on_reload: 重载成功时的回调函数，参数为新配置 dict
            on_error: 重载失败时的回调函数（可选）
        """
        self.config_path = Path(config_path)       # 转换为 Path 对象
        self.on_reload = on_reload                 # 保存重载回调
        self.on_error = on_error                   # 保存错误回调
        self._observer = None                      # watchdog Observer 实例
        self._last_config: Optional[dict] = None   # 上一次加载的配置（用于对比）

    def start(self) -> bool:
        """
        启动文件监听。

        返回：
            bool: True 表示启动成功，False 表示启动失败（如 watchdog 未安装）
        """
        try:
            from watchdog.observers import Observer                    # 文件系统观察者
            from watchdog.events import FileSystemEventHandler         # 文件系统事件处理器

            # 定义事件处理器
            class Handler(FileSystemEventHandler):
                """处理文件系统事件（修改、创建等）"""

                def __init__(self, watcher: "ConfigWatcher"):
                    self.watcher = watcher           # 保存 watcher 引用
                    self._pending = False            # 是否有待处理的重载
                    self._lock = threading.Lock()    # 线程锁，防止并发

                def on_modified(self, event):
                    """
                    文件修改事件处理。

                    当 config.json 被修改时触发。
                    使用 debounce 防止连续写入触发多次重载。
                    """
                    # 只处理目标配置文件
                    if event.src_path != str(self.watcher.config_path):
                        return

                    # 也处理 vim 等编辑器的临时文件重命名
                    # vim 会先写入临时文件，再重命名
                    if event.src_path.endswith((".swp", ".tmp", "~")):
                        return

                    # Debounce：防止连续写入触发多次重载
                    with self._lock:
                        if not self._pending:
                            self._pending = True
                            # 延迟 500ms 后执行重载
                            threading.Timer(0.5, self._do_reload).start()

                def _do_reload(self):
                    """执行重载（延迟后）"""
                    with self._lock:
                        self._pending = False        # 重置 pending 标志
                    self.watcher._reload()

            # 创建观察者和处理器
            handler = Handler(self)
            self._observer = Observer()

            # 监听配置文件所在目录（因为 vim 等编辑器可能用重命名替换文件）
            watch_dir = str(self.config_path.parent)
            self._observer.schedule(handler, watch_dir, recursive=False)
            self._observer.start()

            logger.info(f"[ConfigWatcher] 热重载已启动，监听: {self.config_path}")
            return True

        except ImportError:
            # watchdog 未安装，热重载不可用
            logger.warning(
                "[ConfigWatcher] watchdog 未安装，热重载不可用。"
                "安装方法: pip install watchdog"
            )
            return False

    def stop(self):
        """停止文件监听。"""
        if self._observer:
            self._observer.stop()                  # 停止观察者
            self._observer.join()                  # 等待线程结束
            self._observer = None
            logger.info("[ConfigWatcher] 热重载已停止")

    def _reload(self):
        """
        执行配置重载。

        读取配置文件，验证 JSON 格式，调用回调函数。
        """
        try:
            # 读取配置文件
            with open(self.config_path, encoding="utf-8") as f:
                new_config = json.load(f)

            # 检查是否有需要重启的字段被修改
            restart_fields = self._check_restart_required(new_config)
            if restart_fields:
                logger.warning(
                    f"[ConfigWatcher] 以下字段需要重启才能生效: {restart_fields}"
                )

            # 调用重载回调
            self.on_reload(new_config)

            # 保存当前配置用于下次对比
            self._last_config = new_config

            logger.info("[ConfigWatcher] config.json 已热重载 ✅")

        except json.JSONDecodeError as e:
            # JSON 格式错误
            logger.warning(f"[ConfigWatcher] config.json 格式错误，跳过重载: {e}")
            if self.on_error:
                self.on_error(e)

        except FileNotFoundError:
            # 配置文件不存在
            logger.error(f"[ConfigWatcher] 配置文件不存在: {self.config_path}")
            if self.on_error:
                self.on_error(FileNotFoundError(self.config_path))

        except Exception as e:
            # 其他错误
            logger.error(f"[ConfigWatcher] 重载失败: {e}")
            if self.on_error:
                self.on_error(e)

    def _check_restart_required(self, new_config: dict) -> list[str]:
        """
        检查是否有需要重启的字段被修改。

        参数：
            new_config: 新加载的配置

        返回：
            list[str]: 被修改的需要重启的字段列表
        """
        if self._last_config is None:
            return []  # 首次加载，无需对比

        changed_restart_fields = []

        # 递归检查配置差异
        def check_diff(old: dict, new: dict, prefix: str = ""):
            """递归检查配置差异"""
            for key in set(list(old.keys()) + list(new.keys())):
                full_key = f"{prefix}{key}" if prefix else key

                # 检查是否是需要重启的字段
                if full_key in RESTART_REQUIRED:
                    old_val = old.get(key)
                    new_val = new.get(key)
                    if old_val != new_val:
                        changed_restart_fields.append(full_key)

                # 如果值是 dict，递归检查
                elif key in old and key in new:
                    if isinstance(old[key], dict) and isinstance(new[key], dict):
                        check_diff(old[key], new[key], f"{full_key}.")

        check_diff(self._last_config, new_config)
        return changed_restart_fields

    def force_reload(self):
        """强制重载配置（手动触发）。"""
        self._reload()


def create_config_watcher(
    config_path: str,
    on_reload: Callable[[dict], None],
    config: Optional[dict] = None,
) -> Optional[ConfigWatcher]:
    """
    创建并启动 Config Watcher（工厂函数）。

    根据 config 中的 hot_reload.enabled 决定是否启动监听。

    参数：
        config_path: 配置文件路径
        on_reload: 重载回调
        config: 当前配置（用于检查 hot_reload.enabled）

    返回：
        ConfigWatcher 实例（如果启用）或 None（如果禁用）
    """
    # 检查是否启用热重载
    hot_reload_cfg = (config or {}).get("hot_reload", {})
    enabled = hot_reload_cfg.get("enabled", True)  # 默认启用

    if not enabled:
        logger.info("[ConfigWatcher] 热重载已禁用（hot_reload.enabled=false）")
        return None

    # 创建并启动 watcher
    watcher = ConfigWatcher(config_path, on_reload)
    if watcher.start():
        return watcher
    return None
