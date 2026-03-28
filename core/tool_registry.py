"""
core/tool_registry.py — 工具注册表
职责：维护工具名称 → handler 函数的映射，统一管理工具的注册与执行
升级（Step 08）：在 execute 方法中集成 LoopDetector，检测重复调用
"""

from typing import Callable                               # Callable 类型注解，表示「可调用对象（函数）」
from core.loop_detector import LoopDetector, LoopLevel   # 引入重复调用检测器和级别枚举


class ToolRegistry:
    """
    工具注册表。
    持有所有工具 handler 的字典，并作为工具执行的唯一入口。
    未来要加日志、限速、权限控制，都在这里的 execute() 方法里加。
    """

    def __init__(self):
        # 工具字典：工具名（str） → handler 函数（Callable）
        # handler 签名为 handler(args: dict, base_dir: str) -> str
        self._tools: dict[str, Callable] = {}

        # base_dir 字典：工具名 → 该工具绑定的工作目录
        # 文件/命令工具需要 base_dir 做路径安全检查，echo 等不需要传空字符串
        self._base_dirs: dict[str, str] = {}

        # 重复调用检测器实例，随 ToolRegistry 存活
        # Agent 在每轮新对话开始时通过 reset_loop_detector() 清空其状态
        self._loop_detector = LoopDetector()

    def register(self, name: str, handler: Callable, base_dir: str = "") -> None:
        """
        注册一个工具到注册表。

        参数：
            name:     工具名称，必须与 System Prompt 中声明的工具名完全一致
            handler:  工具处理函数，接收 (args: dict, base_dir: str)，返回结果字符串
            base_dir: 文件/命令工具的根目录，非文件工具传空字符串 ""
        """
        self._tools[name] = handler       # 把 handler 存入工具字典
        self._base_dirs[name] = base_dir  # 记录该工具对应的 base_dir

    def execute(self, name: str, args: dict) -> str:
        """
        执行一次工具调用。执行前先通过 LoopDetector 检测是否有循环风险。

        参数：
            name: 工具名称（来自 ToolParser 解析出的 ToolCall.name）
            args: 工具参数 dict（来自 ToolParser 解析出的 ToolCall.args）

        返回：
            工具结果字符串（正常结果 / 带警告前缀的结果 / 错误字符串）
        """
        # ── Step 08 新增：执行前先做循环检测 ──────────────────────────────
        # 把本次调用信息交给检测器，得到检测结论（OK / WARNING / CRITICAL / BREAKER）
        detection = self._loop_detector.check(name, args)

        # 全局熔断：总调用次数过多，直接返回熔断消息，不执行任何工具
        # LLM 读到熔断消息后会停止调用工具，告知用户
        if detection.level == LoopLevel.BREAKER:
            return detection.message

        # ── 工具存在性检查：防止 LLM 调用一个不存在的工具名 ────────────────
        if name not in self._tools:
            return f"错误：未知工具 '{name}'，已注册的工具：{list(self._tools.keys())}"

        # ── 取出 handler 和对应的 base_dir，准备执行 ────────────────────────
        handler = self._tools[name]                    # handler 是之前 register() 时存入的函数
        base_dir = self._base_dirs.get(name, "")       # 取 base_dir，不存在时默认空字符串

        try:
            # 调用工具 handler，传入 args 和 base_dir
            result = handler(args, base_dir)
        except Exception as e:
            # 捕获 handler 内部未处理的异常，防止单个工具错误导致整个 Agent 崩溃
            result = f"工具 '{name}' 执行时发生内部错误：{e}"

        # ── 如果检测到警告，在结果前拼接警告信息 ──────────────────────────
        # WARNING 和 CRITICAL 不阻止执行，但要让 LLM 看到警告，调整行为
        if detection.level in (LoopLevel.WARNING, LoopLevel.CRITICAL):
            result = f"{detection.message}\n\n---\n工具执行结果：\n{result}"

        return result

    def get_tool_names(self) -> list[str]:
        """返回所有已注册工具的名称列表，供 PromptBuilder 构建工具列表描述"""
        return list(self._tools.keys())

    def reset_loop_detector(self):
        """
        重置检测器状态。
        在 Agent.chat() 每次处理新用户消息前调用，
        保证每轮对话的调用计数从零开始，不被上轮历史干扰。
        """
        self._loop_detector.reset()  # 委托给 LoopDetector 的 reset() 方法
