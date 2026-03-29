"""
context_registry.py — Context Engine 注册表单例

设计目标：
  支持注册多个引擎，通过 ID 字符串查找并实例化。
  整个进程共用一个注册表，避免重复注册和实例散落。
  参考 openclaw src/context-engine/registry.ts

Upgrade 28 新增：
  引擎注册/查找/fallback 逻辑集中在此文件，
  agent.py 只需 get_context_registry().resolve(engine_id) 获取引擎。
"""

import logging                          # 标准日志库，用于注册/查找的可观测性日志
from typing import Callable, Dict, Optional  # 类型注解：工厂函数类型、字典、可选值
from core.context_engine import ContextEngine  # 导入抽象基类，用于类型标注

logger = logging.getLogger(__name__)    # 模块级 logger，日志前缀自动带模块路径

# 引擎工厂函数类型：无参调用后返回一个 ContextEngine 实例
# 为什么用工厂函数而不是直接存实例？
# → 每次 resolve 时新建实例，避免跨 session 共享状态（引擎可能有内部可变状态）
EngineFactory = Callable[[], ContextEngine]


class ContextEngineRegistry:
    """
    Context Engine 注册表。

    职责：
    - register(id, factory)：注册引擎工厂函数
    - get(id)：按 ID 获取新的引擎实例（每次调用工厂函数）
    - resolve(id)：带 fallback 的 get，找不到时自动降级到 'legacy'
    - list_ids()：列出所有已注册的引擎 ID

    单例模式：整个进程通过 get_context_registry() 共享同一个注册表实例，
    避免不同模块各自维护独立的注册表导致引擎丢失。
    """

    def __init__(self):
        # 注册表核心：id → 工厂函数的映射字典
        # 用字典而非列表：O(1) 查找，且 ID 天然唯一
        self._factories: Dict[str, EngineFactory] = {}

    def register(self, engine_id: str, factory: EngineFactory) -> None:
        """
        注册一个引擎工厂函数。

        允许重复注册（覆盖旧工厂），方便测试时替换引擎实现。
        为什么传工厂函数而不是实例？
        → 工厂函数延迟创建，每次 resolve 时才实例化，避免启动时就消耗资源。

        参数：
            engine_id: 引擎唯一标识字符串（如 "legacy" / "smart"）
            factory:   无参可调用对象，调用后返回 ContextEngine 实例
        """
        if engine_id in self._factories:
            # 覆盖注册：给出提示，方便排查意外的重复注册
            logger.debug(f"[context_registry] 引擎 '{engine_id}' 已存在，覆盖注册")
        self._factories[engine_id] = factory  # 存储工厂函数，不立即调用
        logger.info(f"[context_registry] 注册引擎: {engine_id}")

    def get(self, engine_id: str) -> Optional[ContextEngine]:
        """
        根据 ID 获取引擎实例。

        每次调用工厂函数创建新实例（而非缓存），
        这样引擎的内部状态在每次 assemble 时都是干净的。
        如果 ID 不存在，返回 None（调用方负责处理 None）。

        参数：
            engine_id: 要查找的引擎 ID

        返回：
            新创建的 ContextEngine 实例，或 None（ID 不存在时）
        """
        factory = self._factories.get(engine_id)  # 从字典里查工厂函数
        if factory is None:
            # ID 不存在时记录警告日志，返回 None 而不是抛异常
            # 为什么不抛异常？→ 让 resolve() 有机会做 fallback，比直接崩溃更友好
            logger.warning(f"[context_registry] 未找到引擎: {engine_id}")
            return None
        return factory()  # 调用工厂函数，创建并返回新实例

    def list_ids(self) -> list:
        """
        列出所有已注册的引擎 ID。
        用于调试、验收测试、动态展示已支持的引擎列表。
        """
        return list(self._factories.keys())  # 返回副本，避免外部修改注册表

    def resolve(self, engine_id: str) -> ContextEngine:
        """
        带 fallback 的引擎获取——agent.py 应调用此方法。

        逻辑：
        1. 尝试按 engine_id 获取引擎
        2. 找不到时，自动 fallback 到 'legacy' 引擎（向后兼容）
        3. 连 'legacy' 也没注册时，抛 RuntimeError（系统配置错误，必须修复）

        这样 config.json 配置了不存在的引擎 ID 时，系统不会崩溃，
        而是优雅降级到 legacy 行为并记录警告日志。

        参数：
            engine_id: config.json 里配置的引擎 ID

        返回：
            ContextEngine 实例（保证不为 None）

        异常：
            RuntimeError：连 legacy 引擎都没注册时抛出（启动配置错误）
        """
        engine = self.get(engine_id)  # 先按配置的 ID 查找
        if engine is None and engine_id != "legacy":
            # 配置的引擎不存在，fallback 到 legacy（向后兼容，不让系统崩溃）
            logger.warning(
                f"[context_registry] 引擎 '{engine_id}' 不存在，fallback 到 legacy"
            )
            engine = self.get("legacy")  # 再尝试 legacy 引擎
        if engine is None:
            # 连 legacy 都没有：说明启动时没有调用 register_legacy_engine()
            # 这是开发/配置错误，必须抛异常让开发者知道
            raise RuntimeError(
                "Context Engine 'legacy' 未注册，系统无法正常工作。"
                "请在启动时调用 register_legacy_engine()。"
            )
        return engine  # 保证返回非 None 的实例


# ── 全局单例 ────────────────────────────────────────────────────────────────

# 模块级单例变量，整个进程只有一个注册表实例
# 为什么不用类变量（ContextEngineRegistry._instance）？
# → 模块级变量更 Pythonic，且不会因子类继承导致单例污染
_registry: Optional[ContextEngineRegistry] = None  # 初始为 None，首次调用时创建


def get_context_registry() -> ContextEngineRegistry:
    """
    获取全局注册表单例。

    第一次调用时创建实例，后续调用直接返回已有实例。
    线程安全性：Python GIL 保证单进程内赋值是原子操作，
    多线程同时调用最多创建两个实例（后一个覆盖前一个），不会崩溃。
    对于 Agent 场景（asyncio 单线程事件循环），完全安全。
    """
    global _registry           # 声明使用模块级变量（不是局部变量）
    if _registry is None:
        _registry = ContextEngineRegistry()  # 首次调用时创建注册表实例
    return _registry            # 返回单例实例
