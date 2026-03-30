"""
结构化日志管理器
将所有 my_openclaw 日志输出为 JSONL 格式，同时保留可读终端输出
"""

import logging  # Python 标准日志库
import json  # 用于序列化日志对象为 JSON 字符串
import time  # 用于计算延迟（毫秒）
from datetime import datetime, timezone  # 用于生成 ISO 格式时间戳
from logging.handlers import TimedRotatingFileHandler  # 支持按时间轮转的日志处理器
from pathlib import Path  # 用于创建日志目录
from typing import Optional  # 类型注解支持


# ────────────────────────────────────────────────
# JSON 格式化器
# ────────────────────────────────────────────────

class JsonFormatter(logging.Formatter):
    """
    将 LogRecord 格式化为 JSON 字符串（单行）
    固定字段：ts / level / module / event
    扩展字段：session_id / model / latency_ms / input_tokens / output_tokens / tool_name / result_ok / channel
    """

    # 预定义的扩展字段列表（从 extra= 注入）
    # 只处理这些已知字段，避免意外注入敏感数据
    EXTRA_FIELDS = (
        "session_id", "model", "latency_ms",
        "input_tokens", "output_tokens",
        "tool_name", "result_ok",
        "channel", "channel_type", "direction",
        "args_summary", "error_msg"
    )

    def format(self, record: logging.LogRecord) -> str:
        """
        重写 format 方法，将日志记录转为 JSON 字符串
        :param record: Python 日志记录对象
        :return: JSON 格式的单行字符串
        """
        # 构建固定字段
        log_obj = {
            # ISO 格式时间戳（UTC），便于跨时区统一
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            # 日志级别：DEBUG / INFO / WARNING / ERROR / CRITICAL
            "level": record.levelname,
            # module 优先取 extra 中的 log_module，否则取 logger 名去掉 "myoc." 前缀
            "module": getattr(record, "log_module", record.name.replace("myoc.", "")),
            # event 优先取 extra 中的 event，否则取日志消息本身
            "event": getattr(record, "event", record.getMessage()),
        }

        # 追加各模块扩展字段（只追加实际存在的字段，不污染无关记录）
        for key in self.EXTRA_FIELDS:
            value = getattr(record, key, None)  # 从 record 获取扩展字段
            if value is not None:
                log_obj[key] = value  # 存在才加入日志对象

        # 如果有异常信息，追加 traceback
        if record.exc_info:
            log_obj["exc"] = self.formatException(record.exc_info)  # 格式化异常堆栈

        # 序列化为单行 JSON，ensure_ascii=False 支持中文
        return json.dumps(log_obj, ensure_ascii=False)


# ────────────────────────────────────────────────
# 对外 API
# ────────────────────────────────────────────────

def get_logger(module_name: str) -> logging.Logger:
    """
    获取指定模块的 logger
    用法：
        logger = get_logger("llm")
        logger.info("llm_response", extra={"event": "llm_response", "latency_ms": 2134})
    命名规范：myoc.{module_name}，与 Python 日志树层级一致
    :param module_name: 业务模块名（如 llm / tool / channel）
    :return: 配置好的 Logger 实例
    """
    return logging.getLogger(f"myoc.{module_name}")  # 统一前缀 myoc.


def setup_logging(
    log_dir: str = "logs",
    level: str = "INFO",
    console: bool = True,
    backup_count: int = 30
) -> None:
    """
    全局日志初始化，在 main.py 最早处调用一次
    :param log_dir:      日志文件存放目录，默认 logs/
    :param level:        最低日志等级，默认 INFO
    :param console:      是否同时输出到终端（True=开发友好，False=生产模式）
    :param backup_count: 日志保留天数，超过自动删除
    """
    # 获取 myoc 命名空间根 logger，所有 myoc.* logger 都继承自它
    root_logger = logging.getLogger("myoc")
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))  # 设置日志级别

    # 防止重复添加 handler（热重载场景下避免重复输出）
    if root_logger.handlers:
        return

    # ── 文件 Handler（JSONL，按天轮转）──
    Path(log_dir).mkdir(parents=True, exist_ok=True)  # 创建日志目录，不存在则创建
    file_handler = TimedRotatingFileHandler(
        filename=f"{log_dir}/app.jsonl",  # 日志文件路径
        when="midnight",          # 每天零点（UTC）轮转
        interval=1,               # 每 1 天一个文件
        backupCount=backup_count, # 保留最近 N 天
        encoding="utf-8",         # 统一 UTF-8 编码
        utc=True                  # 统一用 UTC 时间命名文件
    )
    file_handler.setFormatter(JsonFormatter())  # 使用 JSON 格式化器
    root_logger.addHandler(file_handler)  # 添加到 root logger

    # ── 终端 Handler（可读文本，带时间戳）──
    if console:
        console_handler = logging.StreamHandler()  # 输出到标准错误流
        console_handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",  # 人类可读格式
                datefmt="%H:%M:%S"  # 时间格式：时:分:秒
            )
        )
        root_logger.addHandler(console_handler)  # 添加终端输出

    # 记录初始化成功的日志
    root_logger.info("setup_logging 完成", extra={
        "event": "logging_init",
        "log_module": "logging",
        "log_dir": log_dir,
        "level": level
    })

    # ── Step 77：挂载广播 Handler（实时推送日志到 WebSocket 客户端）──
    from logging_.broadcaster import BroadcastHandler, get_log_broadcaster
    # 如果广播器已初始化，挂载 BroadcastHandler
    broadcaster = get_log_broadcaster()
    if broadcaster is not None:
        broadcast_handler = BroadcastHandler(broadcaster)
        # 广播 Handler 不加 Formatter（发送的是 dict，在 emit 中直接构造）
        root_logger.addHandler(broadcast_handler)
        # 将 BroadcastHandler 实例存到 broadcaster 上，便于后续注入事件循环
        broadcaster._handler = broadcast_handler
