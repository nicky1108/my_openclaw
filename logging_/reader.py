# logging_/reader.py
# 日志读取器：从 JSONL 文件中按条件过滤和统计日志
# 设计原则：逐行读取，不整体加载到内存，支持大日志文件

import json  # 用于解析 JSONL 行
from pathlib import Path  # 用于跨平台路径处理
from datetime import datetime, timezone, date  # 用于时间范围过滤
from typing import Iterator  # 类型注解支持

class LogReader:
    """从 JSONL 日志文件中按条件读取和统计日志"""

    def __init__(self, log_dir: str = "logs"):
        # 日志文件所在目录，与 setup_logging 的 log_dir 参数保持一致
        self.log_dir = Path(log_dir)

    def read(
        self,
        module: str | None = None,
        level: str | None = None,
        session_id: str | None = None,
        keyword: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """
        从 JSONL 文件中过滤日志，返回匹配的记录列表（倒序，最新在前）
        :param module:     按模块过滤，如 "llm" / "tool" / "session" / "channel"
        :param level:      按日志级别过滤，如 "ERROR" / "INFO"
        :param session_id: 按 session_id 过滤
        :param keyword:    关键词搜索（全文匹配整行 JSON 字符串，不区分大小写）
        :param start:      时间范围起（含）
        :param end:        时间范围止（含）
        :param limit:      分页大小，默认 100
        :param offset:     分页偏移，默认 0
        """
        matched = []
        for raw_line, entry in self._iter_parsed(start, end):
            # 按各过滤条件逐项筛选，有一项不匹配就跳过
            if module and entry.get("module") != module:
                continue
            if level and entry.get("level") != level:
                continue
            if session_id and entry.get("session_id") != session_id:
                continue
            if keyword and keyword.lower() not in raw_line.lower():
                # 关键词搜索：在原始 JSON 字符串中做大小写不敏感匹配
                continue
            matched.append(entry)

        # 倒序排列（最新的日志排在最前面），然后分页截取
        matched.reverse()
        return matched[offset: offset + limit]

    def stats(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict:
        """
        计算指定时间范围内的聚合统计指标
        用于前端统计看板的 4 个数字卡片
        :return: {
            "total_tokens": int,       # 总 Token 消耗（input + output）
            "llm_avg_latency_ms": int, # LLM 平均响应延迟（毫秒）
            "tool_success_rate": float,# 工具调用成功率（0~1）
            "error_count": int,        # ERROR 级别日志数量
        }
        """
        total_tokens = 0
        llm_latencies = []   # 收集所有 llm_response 的延迟，用于求均值
        tool_total = 0       # 工具调用总次数
        tool_ok = 0          # 工具调用成功次数
        error_count = 0      # ERROR 日志数量

        for _, entry in self._iter_parsed(start, end):
            # 统计 ERROR 数量
            if entry.get("level") == "ERROR":
                error_count += 1

            # 统计 LLM Token 和延迟（只看 llm_response 事件）
            if entry.get("event") == "llm_response":
                total_tokens += entry.get("output_tokens", 0)
                total_tokens += entry.get("input_tokens", 0)
                if "latency_ms" in entry:
                    llm_latencies.append(entry["latency_ms"])

            # 统计工具成功率（只看 tool_call 事件）
            if entry.get("event") == "tool_call":
                tool_total += 1
                if entry.get("result_ok", True):
                    # result_ok 默认 True，避免旧日志缺字段时误算为失败
                    tool_ok += 1

        return {
            "total_tokens": total_tokens,
            # 有延迟数据就求均值，否则返回 0
            "llm_avg_latency_ms": int(sum(llm_latencies) / len(llm_latencies)) if llm_latencies else 0,
            # 有工具调用就计算成功率，否则默认 1.0（没调用过 = 没有失败）
            "tool_success_rate": round(tool_ok / tool_total, 4) if tool_total else 1.0,
            "error_count": error_count,
        }

    def _iter_parsed(
        self,
        start: datetime | None,
        end: datetime | None,
    ) -> Iterator[tuple[str, dict]]:
        """
        内部方法：遍历日志文件，逐行解析，yield (原始行字符串, 解析后的 dict)
        按日志文件的日期进行预筛选，避免读取无关文件
        """
        # 找到所有 app*.jsonl 文件（含带日期的和软链接），按名称排序
        log_files = sorted(self.log_dir.glob("app*.jsonl"))
        for f in log_files:
            # 跳过软链接（app.jsonl -> app-today.jsonl），避免重复读取
            if f.is_symlink():
                continue
            try:
                with open(f, "r", encoding="utf-8") as fp:
                    for line in fp:
                        line = line.strip()
                        if not line:
                            # 跳过空行
                            continue
                        try:
                            entry = json.loads(line)
                        except json.JSONDecodeError:
                            # 单行 JSON 损坏不影响其他行，直接跳过
                            continue
                        # 时间范围过滤（解析 ts 字段）
                        if start or end:
                            ts_str = entry.get("ts", "")
                            try:
                                # ts 格式为 ISO 8601，带 Z 结尾，解析为 UTC datetime
                                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                                if start and ts < start:
                                    continue
                                if end and ts > end:
                                    continue
                            except ValueError:
                                # ts 格式异常的行直接跳过
                                continue
                        yield line, entry
            except OSError:
                # 文件无法读取时跳过，不中断整体
                continue
