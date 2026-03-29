"""
tools/system_tools.py — 系统级工具（Upgrade 22 / Upgrade 31 / Upgrade 32）

提供：
  - set_thinking_level：动态切换 LLM 推理深度级别（off/low/medium/high/xhigh），无需重启服务。
  - get_trace_summary：读取最近 N 条 LLM 调用的诊断追踪记录，分析 token 消耗趋势。
  - set_fast_mode：开启/关闭当前会话的 Fast Mode（快速响应模式），跳过 thinking 加速简单问题。

设计说明：
  从 context 里取 llm_client（由 agent.py 的 _run_one_tool_run / _run_one_tool_stream 注入），
  直接修改实例变量，对下一次 LLM 请求立即生效。
  与 spawn_tools.py 的注入机制相同，不需要全局变量。
"""

import json                            # [Upgrade31] 用于解析 trace.jsonl 的 JSON 行
import logging                          # 标准日志库，记录工具调用过程
from pathlib import Path               # [Upgrade31] 用于检查 trace 文件是否存在
from typing import Any                  # 工具参数类型注解

# 引入 thinking provider 常量，用于生成差异化提示信息（GLM/MiniMax vs Anthropic/SiliconFlow）
from core.llm_client import (
    THINKING_PROVIDER_NONE,
    THINKING_PROVIDER_GLM,
    THINKING_PROVIDER_MINIMAX,
)

logger = logging.getLogger(__name__)   # 模块级 logger，记录工具执行日志


# ── set_thinking_level 工具 ───────────────────────────────────────────────────

SET_THINKING_LEVEL_SCHEMA = {
    "name": "set_thinking_level",
    "description": (
        "动态切换 LLM 推理深度级别（off/low/medium/high/xhigh），无需重启服务。\n"
        "系统根据当前模型自动判断 provider，GLM/MiniMax 只支持开/关，"
        "Anthropic/SiliconFlow 支持精细 budget 控制。\n"
        "使用场景：简单问答用 low/off 节省 token；复杂推理任务用 high/xhigh。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "level": {
                "type": "string",
                "enum": ["off", "low", "medium", "high", "xhigh"],
                "description": (
                    "off=关闭(0 token)，low=浅思考(1K)，medium=标准(8K)，"
                    "high=深度(32K)，xhigh=极深(64K)。"
                    "GLM/MiniMax 不区分 low/medium/high/xhigh，只有开和关。"
                ),
            }
        },
        "required": ["level"],
    },
}


async def set_thinking_level(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",                # 工作目录（此工具不需要）
    context: dict[str, Any] = None,   # 框架注入，包含 llm_client（由 agent.py 注入）
) -> str:
    """
    动态修改 LLM 推理深度级别，无需重启服务。
    系统根据当前模型名自动判断 provider，并给出对应的友好提示。

    参数：
        level: off / low / medium / high / xhigh
    """
    level = args.get("level", "off")   # 取目标级别，默认 off（关闭）

    # 校验级别值是否合法，给 LLM 可读的错误提示而不是抛异常
    valid_levels = {"off", "low", "medium", "high", "xhigh"}
    if level not in valid_levels:
        # 无效级别返回错误字符串，让 LLM 自行纠正，不中断对话
        return f"无效级别 {level!r}，可选值：{', '.join(sorted(valid_levels))}"

    # 从 context 里拿 llm_client（由 agent.py 的工具执行逻辑注入，和 spawn_agent 的注入方式相同）
    llm_client = context.get("llm_client") if context else None
    if llm_client is None:
        # llm_client 未注入时返回错误字符串，不崩溃（调用方可查看日志排查）
        logger.error("[set_thinking_level] llm_client 未注入，无法修改 thinking 级别")
        return "[set_thinking_level] 内部错误：llm_client 未注入，无法修改 thinking 级别"

    if level == "off":
        # off 级别：关闭总开关 + 清零 budget，下一轮请求不会发送任何 thinking 参数
        llm_client.thinking_enabled = False   # 关闭总开关
        llm_client.thinking_level   = "off"   # 同步更新级别名，保持状态一致
        llm_client.thinking_budget  = 0        # budget 清零，_should_use_thinking() 也会返回 False
        logger.info(f"[set_thinking_level] thinking 已关闭（level=off），model={llm_client.model!r}")
        return "Thinking 已关闭（level=off），下一轮请求不会发送 thinking 参数。"

    # 非 off 级别：开启总开关 + 更新 budget
    llm_client.thinking_enabled = True    # 打开总开关
    llm_client.thinking_level   = level   # 更新当前级别名

    # 从 thinking_config 的 levels 字典里读对应的 budget token 数
    budget = llm_client.thinking_config.get("levels", {}).get(level, 0)
    llm_client.thinking_budget = budget   # 更新 budget，下一次 _inject_thinking_params 时生效

    logger.info(
        f"[set_thinking_level] thinking 切换为 level={level}，"
        f"budget={budget}，model={llm_client.model!r}，"
        f"provider={llm_client._thinking_provider}"
    )

    # 根据模型推断的 provider 类型，给出差异化提示
    tp    = llm_client._thinking_provider   # 由 _resolve_thinking_provider() 推断的 provider 类型
    model = llm_client.model                # 当前模型名，用于提示信息

    if tp == THINKING_PROVIDER_NONE:
        # 模型不在支持列表里，设置不会生效（但不报错），给出修复建议
        return (
            f"⚠️ 当前模型 {model!r} 未被识别为支持 thinking 的模型，设置不会生效。\n"
            f"支持的模型：claude-* / glm-5/4.7 / MiniMax-M2.7 / DeepSeek-R1 等。\n"
            f"如确认该模型支持 thinking，请在 MODEL_THINKING_RULES 里添加对应关键词。"
        )
    elif tp in (THINKING_PROVIDER_GLM, THINKING_PROVIDER_MINIMAX):
        # GLM / MiniMax 只有开/关，level/budget 数值不影响实际行为，给出说明避免用户困惑
        return (
            f"Thinking 已开启（level={level}）。\n"
            f"注意：模型 {model!r} 只支持 thinking 开/关，不支持 budget 精细控制，"
            f"设成 low/medium/high/xhigh 效果一样。"
        )
    else:
        # Anthropic / SiliconFlow：精细控制生效，返回 budget 数值让用户确认
        return f"Thinking 级别已切换为 {level}（budget={budget} token，模型：{model!r}）。"


# ── 注册入口 ──────────────────────────────────────────────────────────────────
# SKILL_HANDLERS 和 SKILL_TOOL_SCHEMAS 是工具注册的标准接口，
# 与 spawn_tools.py / echo.py 等其他工具文件格式相同，方便统一注册


# ── get_trace_summary 工具（Upgrade 31）──────────────────────────────────────

GET_TRACE_SUMMARY_SCHEMA = {
    "name": "get_trace_summary",                  # 工具名，LLM 通过此名称调用
    "description": (
        "读取最近 N 条 LLM 调用的诊断追踪记录，分析 token 消耗趋势。\n"
        "用于回答'为什么这次花了这么多 token'这类诊断问题。\n"
        "需要先在 config.json 里开启 diagnostics.trace_enabled = true 才有数据。"
    ),
    "parameters": {
        "type": "object",                         # 参数类型为 JSON 对象
        "properties": {
            "n": {
                "type": "integer",                # 整数类型
                "description": "读取最近多少条记录，默认 10",  # 参数说明
                "default": 10,                    # 默认值为 10 条
            }
        },
    },
}


async def get_trace_summary(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入，包含 n 等参数）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（此工具从 llm_client.config 读取 trace 路径）
) -> str:
    """
    读取最近 N 条 trace 记录，返回 LLM 调用的 token 趋势摘要。
    用于回答 "为什么这次花了这么多 token？" 这类诊断问题。
    """
    # 从参数中取 n，默认读取最近 10 条记录
    n = int(args.get("n", 10))

    # 从 context 里的 llm_client 取 config，获取 trace 文件路径
    llm_client = context.get("llm_client") if context else None  # 由 agent.py 注入
    if llm_client and hasattr(llm_client, "config"):
        # 从 llm_client 的 config 中读取 diagnostics 配置，获取 trace 文件路径
        trace_file = llm_client.config.get("diagnostics", {}).get(
            "trace_file", "data/logs/trace.jsonl"  # 默认路径与 trace.py 一致
        )
    else:
        # llm_client 未注入或无 config 属性时，使用默认路径
        trace_file = "data/logs/trace.jsonl"

    # 检查 trace 文件是否存在（未开启 trace 或从未运行过时文件不存在）
    if not Path(trace_file).exists():
        return f"trace 文件不存在: {trace_file}（是否已开启 diagnostics.trace_enabled？）"

    try:
        # 读取 trace 文件的所有行（JSONL 格式，每行一条 JSON 记录）
        with open(trace_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
        # 取最后 N 行（最近的 N 条记录），如果总行数不足 N 则全部返回
        recent_lines = lines[-n:] if len(lines) > n else lines

        # 逐行解析 JSON，跳过空行
        records = []
        for line in recent_lines:
            line = line.strip()            # 去除首尾空白和换行符
            if line:
                records.append(json.loads(line))  # 解析 JSON 字符串为 dict

        # trace 文件存在但内容为空的情况
        if not records:
            return "trace 文件为空，暂无记录"

        # 格式化摘要输出：每条记录一行，包含时间戳、stage、消息数、token 估算等关键字段
        summary_lines = [f"最近 {len(records)} 条 LLM 调用追踪记录：\n"]
        for r in records:
            ts = r.get("ts", "")[:19]                  # 截取到秒（去掉毫秒和时区后缀）
            stage = r.get("stage", "")                  # 调用阶段
            msg_count = r.get("message_count", 0)       # 消息条数
            token_est = r.get("token_estimate", 0)      # token 估算值
            note = r.get("note", "")                    # 备注信息
            error = r.get("error", "")                  # 错误信息
            digest_short = r.get("messages_digest", "")[:8]  # MD5 指纹只显示前 8 位（足够区分）

            # 拼接一行摘要：[时间] stage  msg=N  token≈N  digest=前8位
            line = f"  [{ts}] {stage:20s} msg={msg_count:3d}  token≈{token_est:6d}  digest={digest_short}"
            if note:
                line += f"  [{note}]"              # 有备注时追加显示
            if error:
                line += f"  ⚠️ {error[:50]}"       # 有错误时追加显示（截取前 50 字符避免过长）
            summary_lines.append(line)

        # 用换行符拼接所有摘要行，返回给 LLM
        return "\n".join(summary_lines)

    except Exception as e:
        # 读取或解析失败时返回错误信息（不崩溃，让 LLM 知道出了什么问题）
        return f"读取 trace 文件失败: {e}"


# ── set_fast_mode 工具（Upgrade 32）────────────────────────────────────────────

SET_FAST_MODE_SCHEMA = {
    "name": "set_fast_mode",                       # 工具名，LLM 通过此名称调用
    "description": (
        "开启或关闭当前会话的 Fast Mode（快速响应模式）。\n"
        "开启后跳过 thinking，响应更快；关闭后恢复正常推理。\n"
        "适用场景：简单问答开启 fast mode 节省时间，复杂推理关闭 fast mode 保持深度思考。"
    ),
    "parameters": {
        "type": "object",                          # 参数类型为 JSON 对象
        "properties": {
            "enabled": {
                "type": "boolean",                 # 布尔类型
                "description": "true = 开启快速模式（跳过 thinking），false = 关闭快速模式（恢复正常推理）",
            }
        },
        "required": ["enabled"],                   # enabled 为必填参数
    },
}


async def set_fast_mode(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入，包含 enabled 参数）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（包含 session_id 和 session_manager）
) -> str:
    """
    设置当前 session 的 Fast Mode 开关。
    enabled=true -> 关闭 thinking，后续问题快速响应
    enabled=false -> 恢复 thinking，后续问题正常推理
    """
    enabled = args.get("enabled")                  # 取 enabled 参数（LLM 传入的可能是 bool 或 string）
    if enabled is None:                            # enabled 未传时返回错误提示
        return "错误：enabled 参数不能为空（true 或 false）"

    # 把 enabled 转为 bool（LLM 可能传 string "true"/"false"）
    if isinstance(enabled, str):                   # 字符串类型需要解析
        enabled = enabled.strip().lower() in ("true", "1", "yes")  # 这些值视为 True
    enabled = bool(enabled)                        # 确保最终是 bool 类型

    # 从 context 里获取 session_id（由 agent.py 注入）
    session_id = context.get("session_id", "") if context else ""  # 获取当前会话 ID
    if not session_id:                             # session_id 为空时返回错误
        return "错误：未找到当前 session_id"

    # 通过 SessionManager 获取当前 session 实例
    from core.session_manager import get_session_manager  # 延迟导入，避免循环依赖
    session_manager = get_session_manager()               # 获取 SessionManager 单例
    session = session_manager.get_session(session_id)  # 用 session_id 查找 session
    if not session:                                  # session 不存在时返回错误
        return f"未找到 session: {session_id}"

    session.fast_mode = enabled                      # 修改内存状态，立即生效（下次 LLM 调用读取此值）
    await session_manager.flush_session(session)     # 持久化到磁盘（重启后恢复）

    # 构建返回消息，告知用户当前状态
    status = "已开启" if enabled else "已关闭"          # 中文状态文字
    note = "（后续问题将跳过推理，快速响应）" if enabled else "（恢复正常推理模式）"  # 补充说明
    logger.info(f"[set_fast_mode] session={session_id}, fast_mode={enabled}")  # 记录日志便于调试
    return f"Fast Mode {status}{note}"


SKILL_HANDLERS = {
    "set_thinking_level": set_thinking_level,  # 工具名 → 处理函数的映射
    "get_trace_summary": get_trace_summary,    # [Upgrade31] 新增 trace 摘要工具
    "set_fast_mode": set_fast_mode,            # [Upgrade32] 新增 fast mode 开关工具
}

SKILL_TOOL_SCHEMAS = [SET_THINKING_LEVEL_SCHEMA, GET_TRACE_SUMMARY_SCHEMA, SET_FAST_MODE_SCHEMA]  # 工具 schema 列表，供 PromptBuilder 生成 function calling 定义
