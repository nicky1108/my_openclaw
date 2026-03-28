"""
core/loop_detector.py — 重复工具调用检测
职责：检测 Agent 是否陷入「反复调用同一工具」的死循环
原理：为每次工具调用生成「指纹」（工具名 + 参数的 MD5 哈希），
      统计同一指纹出现次数，按阈值分三级处理

阈值来源：参考 OpenClaw tool-loop-detection.ts 中的常量值
  TOOL_CALL_HISTORY_SIZE = 30    — 保留最近 N 条调用记录
  WARNING_THRESHOLD      = 10   — 同一指纹 10 次：WARNING 级别
  CRITICAL_THRESHOLD     = 20   — 同一指纹 20 次：CRITICAL 级别
  GLOBAL_CIRCUIT_BREAKER = 30   — 总调用次数 30 次：全局熔断

升级（Upgrade 06）：新增序列滑动窗口检测
  - 新增 call_sequence 列表，记录最近 N 次工具调用名称
  - 检测 A→B→A→B 交替循环模式（如 file_reader → memory_save → file_reader → memory_save）
  - 检测到模式时触发 CRITICAL 级别告警，并写入 data/loop_logs.jsonl 日志
"""

import hashlib   # Python 标准库：提供 md5 等哈希算法，用于生成工具调用指纹
import json      # Python 标准库：将 args dict 序列化为字符串，作为哈希输入
import time      # Upgrade06：用于记录日志时间戳
import os        # Upgrade06：用于创建日志目录
from pathlib import Path  # Upgrade06：用于处理日志文件路径
from dataclasses import dataclass, field  # dataclass 让类只需声明字段，自动生成 __init__
from enum import Enum                     # Enum 定义枚举类型，让级别判断更清晰


# ── 阈值常量（对应 OpenClaw 源码中的 DEFAULT_LOOP_DETECTION_CONFIG）──────────
TOOL_CALL_HISTORY_SIZE = 30    # 滑动窗口大小：只记录最近 30 次调用，超出则丢弃最旧的
WARNING_THRESHOLD = 10         # 同一工具调用指纹出现 10 次：发出警告，提醒 LLM 注意
CRITICAL_THRESHOLD = 20        # 同一工具调用指纹出现 20 次：严重警告，强烈建议停止
GLOBAL_CIRCUIT_BREAKER = 30    # 总调用次数（不论指纹）达到 30 次：全局熔断，强制停止


class LoopLevel(Enum):
    """检测结果的严重程度，用于 ToolRegistry 决定如何处理检测结果"""
    OK = "ok"               # 正常，未检测到循环迹象
    WARNING = "warning"     # 警告：同一指纹重复 WARNING_THRESHOLD 次
    CRITICAL = "critical"   # 严重：同一指纹重复 CRITICAL_THRESHOLD 次
    BREAKER = "breaker"     # 全局熔断：总调用次数超过 GLOBAL_CIRCUIT_BREAKER


@dataclass
class LoopDetectionResult:
    """check() 方法的返回值，携带检测结论和给 LLM 看的消息"""
    level: LoopLevel           # 这次检测的严重级别
    message: str               # 警告/熔断文本，会被混入工具结果中让 LLM 读到
    fingerprint: str = ""      # 触发检测的调用指纹（仅在非 OK 时有意义，便于调试）
    count: int = 0             # 该指纹或总调用的出现次数
    should_compact: bool = False  # Upgrade10：是否应触发 compaction（检测到严重循环时）


@dataclass
class LoopDetector:
    """
    重复调用检测器实例。
    每个 ToolRegistry 持有一个，随 Agent 实例存活，每轮新对话前 reset()。
    """
    # 调用历史：存储 (fingerprint, tool_name) 元组，最多保留 TOOL_CALL_HISTORY_SIZE 条
    call_history: list = field(default_factory=list)

    # 指纹计数器：fingerprint → 在当前滑动窗口内出现的次数
    # 窗口滑动时同步减少被移出记录的计数，保持计数与历史一致
    call_fingerprints: dict = field(default_factory=dict)

    # 全局总调用次数：从 reset() 之后开始计数，用于全局熔断检查
    total_calls: int = 0

    # ── Upgrade06 新增：序列滑动窗口检测相关属性 ──────────────────────────────
    call_sequence: list = field(default_factory=list)  # 最近 N 次工具调用的名称序列
    SEQUENCE_WINDOW: int = 8   # 滑动窗口大小：保留最近 8 次调用
    PATTERN_LEN: int = 4       # 检测长度 >= 4 的重复模式（A→B→A→B）

    def _make_fingerprint(self, tool_name: str, args: dict) -> str:
        """
        生成工具调用的唯一指纹字符串。
        格式："{tool_name}:{args 的 MD5 哈希值}"

        为什么需要哈希而不是直接拼字符串？
        → write_file 的 content 参数可能有几千字，哈希后固定 32 字符，存储和比较都更快
        → sort_keys=True 保证 {"b":2,"a":1} 和 {"a":1,"b":2} 产生相同指纹（内容等价）
        """
        # sort_keys=True：按 key 字母序排列，保证相同内容不同顺序的 dict 得到相同序列化结果
        # ensure_ascii=False：保留中文等非 ASCII 字符，避免编码差异影响指纹
        args_str = json.dumps(args, sort_keys=True, ensure_ascii=False)

        # md5 哈希：速度快，对防循环场景够用（不是安全场景，不需要 sha256 的强度）
        hash_str = hashlib.md5(args_str.encode("utf-8")).hexdigest()

        # 返回 "tool_name:哈希值" 格式，工具名前缀防止不同工具的 args 碰撞
        return f"{tool_name}:{hash_str}"

    def check(self, tool_name: str, args: dict) -> LoopDetectionResult:
        """
        在执行工具前调用，检查本次调用是否触发循环警告。

        检查顺序：
        1. 全局熔断（总次数）→ 优先级最高，触发则直接阻断工具执行
        2. CRITICAL 警告（同一指纹次数）→ 执行工具但插入严重警告
        3. WARNING 警告（同一指纹次数）→ 执行工具但插入轻度警告
        4. 正常 → 执行工具，不附加任何信息
        """
        # 先生成本次调用的指纹，后续所有检查都基于这个指纹
        fingerprint = self._make_fingerprint(tool_name, args)

        # ── 全局熔断检查（先于指纹检查，因为优先级最高）─────────────────
        # 每次 check() 都让总调用计数 +1，不论是否重复
        self.total_calls += 1
        if self.total_calls >= GLOBAL_CIRCUIT_BREAKER:
            # 总次数超限：直接返回 BREAKER 级别，ToolRegistry 会阻止工具执行
            return LoopDetectionResult(
                level=LoopLevel.BREAKER,
                message=(
                    f"[全局熔断] 本轮对话工具调用总次数已达 {self.total_calls} 次，"
                    f"超过上限 {GLOBAL_CIRCUIT_BREAKER}，强制停止执行。"
                    f"请告知用户当前状态，不要再调用任何工具。"
                ),
                fingerprint=fingerprint,
                count=self.total_calls,
                should_compact=True,  # Upgrade10：触发 compaction
            )

        # ── 更新指纹计数（滑动窗口内的同一指纹出现次数）────────────────
        # get() 第二个参数为默认值 0，首次出现时从 0 开始计数
        self.call_fingerprints[fingerprint] = (
            self.call_fingerprints.get(fingerprint, 0) + 1
        )
        # 记录本次更新后的出现次数，用于后续阈值比较
        count = self.call_fingerprints[fingerprint]

        # ── 维护调用历史滑动窗口 ─────────────────────────────────────────
        # 把本次调用追加到历史末尾
        self.call_history.append((fingerprint, tool_name))

        # 如果历史超出窗口大小，弹出最旧的一条
        if len(self.call_history) > TOOL_CALL_HISTORY_SIZE:
            oldest = self.call_history.pop(0)  # 取出并移除第一条（最旧的）

            # 同步减少被移出记录的指纹计数，保持计数与窗口内历史一致
            oldest_fp = oldest[0]  # oldest 是 (fingerprint, tool_name) 元组，取指纹部分
            if oldest_fp in self.call_fingerprints:
                self.call_fingerprints[oldest_fp] -= 1
                # 计数降到 0 时从字典中删除，避免字典无限膨胀
                if self.call_fingerprints[oldest_fp] <= 0:
                    del self.call_fingerprints[oldest_fp]

        # ── Upgrade06 新增：序列滑动窗口检测 ───────────────────────────────────
        # 把工具名追加到序列末尾
        self.call_sequence.append(tool_name)
        # 超出窗口大小，丢掉最早的那条
        if len(self.call_sequence) > self.SEQUENCE_WINDOW:
            self.call_sequence.pop(0)

        # 检测 A→B→A→B 交替模式
        pattern_result = self._detect_alternating_pattern()
        if pattern_result is not None:
            return pattern_result  # 检测到模式，返回对应告警级别

        # ── CRITICAL 阈值检查 ──────────────────────────────────────────
        if count >= CRITICAL_THRESHOLD:
            # 达到严重阈值：返回 CRITICAL，ToolRegistry 会执行工具但拼接严重警告
            return LoopDetectionResult(
                level=LoopLevel.CRITICAL,
                message=(
                    f"[严重警告] 工具 '{tool_name}' 以相同参数被调用了 {count} 次，"
                    f"很可能陷入死循环。请停止重复调用，换一种思路解决问题，"
                    f"或者直接告知用户你遇到了什么障碍。"
                ),
                fingerprint=fingerprint,
                count=count,
                should_compact=True,  # Upgrade10：触发 compaction
            )

        # ── WARNING 阈值检查 ───────────────────────────────────────────
        if count >= WARNING_THRESHOLD:
            # 达到警告阈值：返回 WARNING，ToolRegistry 会执行工具但拼接警告
            return LoopDetectionResult(
                level=LoopLevel.WARNING,
                message=(
                    f"[警告] 工具 '{tool_name}' 以相同参数已被调用 {count} 次，"
                    f"请检查是否在循环。如果问题已解决，请直接回复用户。"
                ),
                fingerprint=fingerprint,
                count=count,
                should_compact=False,
            )

        # ── 正常情况：未触发任何阈值 ──────────────────────────────────
        return LoopDetectionResult(
            level=LoopLevel.OK,
            message="",          # 正常时 message 为空，不影响工具结果
            fingerprint=fingerprint,
            count=count,
            should_compact=False,
        )

    # ── Upgrade06 新增：交替模式检测方法 ──────────────────────────────────────

    def _detect_alternating_pattern(self) -> LoopDetectionResult | None:
        """
        检测调用序列中是否存在 A→B→A→B 式的交替循环模式。

        检测逻辑：
          取最近 PATTERN_LEN 次调用（默认 4），检查是否满足：
            seq[0] == seq[2] and seq[1] == seq[3] and seq[0] != seq[1]
          即：工具 A 调用完之后调用工具 B，B 之后又回到 A，A 之后又是 B——确认循环。

        为什么 PATTERN_LEN=4 而不是 2（连续相同）？
          连续相同已经由指纹检测处理了。
          这里专门处理「看起来在做不同事，但其实在绕圈」的情况，
          比如 file_reader → memory_save → file_reader → memory_save，
          每次工具都不同，但序列在重复。

        返回 LoopDetectionResult（CRITICAL 级别）或 None（没有模式）。
        """
        seq = self.call_sequence  # 当前滑动窗口内的调用序列

        if len(seq) < self.PATTERN_LEN:
            return None  # 序列还不够长，无法判断，直接返回 None

        # 取最后 PATTERN_LEN 个调用
        window = seq[-self.PATTERN_LEN:]   # 例如 ["file_reader", "memory_save", "file_reader", "memory_save"]

        # 检查 A→B→A→B 模式：奇数位置都相同，偶数位置都相同，且 A ≠ B
        a = window[0]   # 第一个工具名（A）
        b = window[1]   # 第二个工具名（B）

        if a == b:
            return None  # A 和 B 相同，是连续相同调用，由指纹检测处理，这里不管

        # 检查窗口里是否满足 A B A B 模式
        is_alternating = all(
            (window[i] == a if i % 2 == 0 else window[i] == b)  # 偶数位 = A，奇数位 = B
            for i in range(self.PATTERN_LEN)
        )

        if is_alternating:
            # 检测到交替循环：日志落盘 + 返回 CRITICAL 结果
            self._log_pattern(a, b, window)    # 写入 data/loop_logs.jsonl
            return LoopDetectionResult(
                level=LoopLevel.CRITICAL,
                message=(
                    f"检测到交替循环模式：{a} → {b} → {a} → {b}，"
                    f"共 {self.PATTERN_LEN} 次，可能陷入无效循环。"
                ),
                fingerprint=f"{a}→{b}→{a}→{b}",
                count=self.PATTERN_LEN,
                should_compact=True   # 触发 compaction（调用方检查此字段）
            )

        return None  # 没有交替模式，返回 None

    def _log_pattern(self, tool_a: str, tool_b: str, sequence: list[str]) -> None:
        """
        把循环模式检测记录写入 data/loop_logs.jsonl（每行一条 JSON）。
        用于离线分析 Agent 行为，找出常见的循环场景并优化 Prompt。
        """
        # 确定日志目录：项目根目录下的 data/ 文件夹
        # __file__ 是当前文件路径，.parent.parent 是项目根目录
        log_dir = Path(__file__).parent.parent / "data"
        log_dir.mkdir(exist_ok=True)  # data/ 不存在时自动创建

        log_path = log_dir / "loop_logs.jsonl"  # jsonl 格式：每行是独立的 JSON 对象

        record = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),  # 记录时间
            "pattern": f"{tool_a}→{tool_b}→{tool_a}→{tool_b}",  # 模式描述
            "sequence": sequence,  # 完整的滑动窗口序列，便于上下文分析
        }

        # 追加写入，不覆盖历史
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")  # 每行一条 JSON

    def reset(self):
        """
        清空所有检测状态，在每轮新对话开始时调用。
        不 reset 的话，上一轮对话积累的计数会影响本轮对话的判断。
        """
        self.call_history.clear()       # 清空调用历史列表
        self.call_fingerprints.clear()  # 清空指纹计数字典
        self.total_calls = 0            # 重置总调用计数为 0
        self.call_sequence.clear()      # Upgrade06：清空调用序列
