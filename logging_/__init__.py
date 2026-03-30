# logging_ 包标记
# 统一导出 get_logger 和 setup_logging，外部模块只需 from logging_ import get_logger

from logging_.manager import get_logger, setup_logging  # 从管理器模块导入核心函数

__all__ = ["get_logger", "setup_logging"]  # 控制 from logging_ import * 的导出范围

# Step 77：导出广播器相关类
from .broadcaster import LogBroadcaster, BroadcastHandler, init_broadcaster, get_log_broadcaster
from .reader import LogReader
