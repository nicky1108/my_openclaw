"""
tools/shell_runner.py — Shell 命令执行工具
职责：执行 shell 命令，返回 stdout / stderr / 退出码
安全分三层：
  第一层（最高优先级）：DANGEROUS_PATTERNS 正则拦截，直接拒绝危险命令
  第二层：SAFE_COMMANDS 白名单，不在白名单的命令返回「需要审批」
  第三层：执行白名单命令，30 秒超时兜底防止挂死

设计来源：参考 OpenClaw exec-approvals-allowlist.ts 和 exec-safe-bin-policy-profiles.ts
  OpenClaw DEFAULT_SAFE_BINS = ["cut", "uniq", "head", "tail", "tr", "wc"]
  我们的实现更宽松，保留常用开发命令，后续可收紧

升级（Upgrade 01）：使用 asyncio.create_subprocess_exec 替代 subprocess.run
  实现真正的异步子进程执行，不阻塞事件循环

升级（Upgrade 06）：审批改为推送 event 帧
  - 新增 gateway 和 session_id 参数，支持通过 Gateway 推送审批弹窗
  - 有 Gateway 时走真实弹窗审批流程，无 Gateway 时降级到文字提示兜底
"""

import asyncio   # asyncio.create_subprocess_exec：真正异步的子进程，不阻塞事件循环
import json       # 标准库：用于 trust_command_handler 返回 JSON 格式结果
import logging    # 标准库：日志记录（Upgrade17 新增：后台进程启动日志）
import shlex      # Python 标准库：正确解析 shell 命令行（处理引号、转义等）
import re         # Python 标准库：正则表达式，用于危险模式匹配

logger = logging.getLogger(__name__)  # 创建与当前模块同名的 logger

from core.config_loader import get_safe_commands, trust_add  # Upgrade05：从配置中心读取白名单，支持运行时追加
from types_ import ToolResult  # Upgrade06：使用统一的 ToolResult 类型

# ── 第一层安全：白名单（Upgrade05：改为从 config.json 动态加载）──────────────
# 白名单命令集合不再硬编码，改为调用 get_safe_commands() 从配置中心获取
# 原则：只读操作、无副作用的系统查询、文本处理工具
# 来源：参考 OpenClaw DEFAULT_SAFE_BINS，由 config.json 统一管理

# ── 第二层安全：危险模式黑名单 ─────────────────────────────────────────────
# 这些模式的命令直接拒绝，不进入白名单检查，也不进入审批流程
# 原则：破坏性操作 + 权限提升 + 网络通信 + 命令注入向量 一律列为危险
DANGEROUS_PATTERNS = [
    r"\brm\b",       # rm 删除文件，不可逆，拒绝
    r"\brmdir\b",    # rmdir 删除目录，不可逆，拒绝
    r"\bsudo\b",     # sudo 权限提升，可绕过所有限制，拒绝
    r"\bsu\b",       # su 切换用户，同上，拒绝
    r"\bchmod\b",    # chmod 修改文件权限，可能破坏安全边界
    r"\bchown\b",    # chown 修改文件所有者，同上
    r"\bdd\b",       # dd 直接读写磁盘块设备，极其危险
    r"\bmkfs\b",     # mkfs 格式化磁盘，会清空数据
    r">",            # 重定向写文件，可绕过 file_writer 的路径安全检查
    r"\|.*bash",     # 管道给 bash，classic 命令注入向量
    r"\|.*sh\b",     # 管道给 sh，同上
    r"\beval\b",     # eval 执行字符串作为代码，代码注入
    r"\bexec\b",     # exec 替换当前进程，可能逃逸限制
    r"&&.*rm",       # 链式命令中含 rm，隐藏在后面的删除操作
    r"\bnc\b",       # netcat 网络通信，可建立任意连接
]

# 命令执行超时时间（秒）：防止 Agent 因一个挂死的命令永远等待
COMMAND_TIMEOUT_SECONDS = 30


def _is_dangerous(command: str) -> bool:
    """
    检查命令字符串是否匹配任意一条危险模式。
    只要匹配到一条就返回 True，全部不匹配才返回 False。
    """
    for pattern in DANGEROUS_PATTERNS:
        # re.search 在命令字符串的任意位置查找匹配，不要求从头匹配
        if re.search(pattern, command):
            return True  # 找到危险模式，立即返回 True，不需要继续检查
    return False  # 所有模式都没命中，命令通过危险检查


def _get_base_command(command: str) -> str:
    """
    从命令字符串中提取「命令名」（第一个 token 的文件名部分）。
    用于在 SAFE_COMMANDS 集合中查找。

    示例：
        "ls -la /tmp"          → "ls"
        "/usr/bin/python3 a.py" → "python3"
        "grep -r 'error' ."    → "grep"
    """
    try:
        # shlex.split 能正确处理带引号的命令，比简单的 split() 更准确
        # 例如：'echo "hello world"' → ["echo", "hello world"]（不会把引号内的空格拆开）
        tokens = shlex.split(command)
        if tokens:
            # 取第一个 token（命令部分），再提取路径的最后一段（文件名）
            # 用 split("/")[-1] 处理 Linux 绝对路径，split("\\")[-1] 处理 Windows 路径
            return tokens[0].split("/")[-1].split("\\")[-1].lower()
    except ValueError:
        # shlex.split 在引号不匹配时会抛 ValueError，安全起见返回空字符串
        pass
    return ""  # 无法解析命令时，返回空字符串，后续白名单检查会拒绝


async def execute_shell_handler(
    params: dict,
    gateway=None,        # Upgrade06：Gateway 实例（可选，有则走弹窗审批，无则走文字提示兜底）
    session_id: str = "" # Upgrade06：当前 Session ID（审批弹窗需要知道推给哪个前端）
) -> ToolResult:
    """
    Upgrade06：执行 shell 命令，返回 ToolResult 结果。
    支持通过 Gateway 推送审批弹窗，实现真正的异步审批流程。

    参数：
        params: 包含 command（命令）和 explanation（用途说明）
        gateway: Gateway 实例，用于推送审批弹窗（可选）
        session_id: 当前 Session ID，用于确定审批弹窗推送给哪个客户端

    返回：
        ToolResult：统一的结果类型，包含 success、output、error 字段
    """
    # 从 params 取 command，strip() 去除首尾空白
    command = params.get("command", "").strip()
    # 从 params 取 explanation，用于审批弹窗显示命令用途
    explanation = params.get("explanation", "").strip()

    if not command:
        # 命令为空：返回错误结果
        return ToolResult(
            success=False,
            error={"code": "MISSING_COMMAND", "message": "错误：缺少 command 参数"}
        )

    # ── 第二层：危险模式检查（优先级最高，直接拒绝）──────────────────────
    if _is_dangerous(command):
        return ToolResult(
            success=False,
            error={
                "code": "DANGEROUS_COMMAND",
                "message": (
                    f"拒绝执行：命令 '{command}' 匹配了危险模式（如删除、权限提升、网络操作等），"
                    f"此类命令不被允许执行。"
                )
            }
        )

    # ── 第一层：白名单检查 ────────────────────────────────────────────────
    base_cmd = _get_base_command(command)  # 提取命令名，如 "ls"
    if base_cmd not in get_safe_commands():   # Upgrade05：从配置中心动态读白名单，支持 trust_add 追加
        # 不在白名单：Upgrade06 改为通过 Gateway 推送审批弹窗
        if gateway is not None and session_id:
            # 有 Gateway 实例：走真实的弹窗审批流程（Upgrade 06 升级后）
            approved = await gateway.request_approval(
                session_id=session_id,
                command=command,
                explanation=explanation if explanation else f"执行命令：{command}"
            )
            if not approved:
                # 用户拒绝：返回拒绝结果，Agent 会知道用户不允许
                return ToolResult(
                    success=False,
                    error={"code": "USER_REJECTED", "message": f"用户拒绝执行命令：{command}"}
                )
            # 用户允许：不 return，继续往下执行命令
        else:
            # 无 Gateway（CLI 模式或单元测试）：降级到文字提示兜底，保持向前兼容
            return ToolResult(
                success=False,
                error={
                    "code": "APPROVAL_REQUIRED",
                    "message": (
                        f"命令 '{command}' 不在白名单中，需要用户审批。\n"
                        f"白名单命令：{', '.join(sorted(get_safe_commands()))}\n"
                        f"请告知用户：你需要执行 '{command}'，是否允许？"
                    )
                }
            )

    # ── 确定工作目录：Upgrade17 新增 workdir 参数，兼容旧版 cwd ───────────
    # 优先用 workdir（新参数），其次用 cwd（旧参数），都没有则用 None（继承当前目录）
    raw_workdir = params.get("workdir", "") or params.get("cwd", "")

    # Upgrade17 新增：解析 workdir 并做安全校验
    resolved_cwd = None  # None 表示继承当前目录（asyncio.create_subprocess_exec 的默认行为）
    if raw_workdir and raw_workdir != ".":
        import pathlib as _pathlib  # 延迟导入，避免影响模块加载时间
        try:
            # 把 workdir 转成绝对路径，解析 ../ 等相对路径，防止路径穿越
            wd_path = _pathlib.Path(raw_workdir).resolve()
            # 安全检查：禁止在系统目录下执行命令，防止破坏操作系统
            # 危险系统目录列表；macOS 下 /etc→/private/etc，所以同时列出两种形式
            DANGEROUS_DIRS = [
                "/etc", "/bin", "/sbin", "/usr/bin", "/usr/sbin", "/boot", "/sys", "/proc",
                "/private/etc", "/private/bin", "/private/sbin",  # macOS 下的真实路径
            ]
            for danger in DANGEROUS_DIRS:
                if str(wd_path).startswith(danger):
                    return ToolResult(
                        success=False,
                        error={
                            "code": "DANGEROUS_WORKDIR",
                            "message": f"安全拒绝：workdir {wd_path!r} 是系统目录，不允许在此执行命令"
                        }
                    )
            # workdir 必须存在，不存在时给出明确提示而非 FileNotFoundError
            if not wd_path.exists():
                return ToolResult(
                    success=False,
                    error={"code": "WORKDIR_NOT_FOUND", "message": f"workdir 不存在：{wd_path}"}
                )
            resolved_cwd = str(wd_path)  # 转为字符串供 subprocess 使用
        except Exception as e:
            return ToolResult(
                success=False,
                error={"code": "WORKDIR_ERROR", "message": f"workdir 解析失败：{e}"}
            )

    # Upgrade17 新增：后台运行支持
    # background=True 时，用 Popen 立即返回 PID，不等待命令结束
    background: bool = bool(params.get("background", False))
    if background:
        import subprocess as _subprocess  # 延迟导入，仅后台模式时使用
        import tempfile as _tempfile  # 用于创建输出重定向文件

        # 创建临时文件用于捕获 stdout/stderr（供 process_output 读取）
        stdout_file = _tempfile.NamedTemporaryFile(mode='w', suffix='.stdout', delete=False)
        stderr_file = _tempfile.NamedTemporaryFile(mode='w', suffix='.stderr', delete=False)
        stdout_path = stdout_file.name
        stderr_path = stderr_file.name
        stdout_file.close()
        stderr_file.close()

        # Popen 创建子进程但不等待结束，适合需要在后台长期运行的命令
        # shell=True：让 shell 解析命令，兼容复杂命令语法（后台模式可接受此风险）
        proc_bg = _subprocess.Popen(
            command,
            shell=True,                   # 后台运行用 shell=True，兼容复杂命令
            cwd=resolved_cwd,             # 指定工作目录（None 表示继承当前目录）
            stdout=open(stdout_path, 'wb'),  # 重定向到临时文件
            stderr=open(stderr_path, 'wb'),  # 重定向到临时文件
        )
        logger.info(f"[shell_runner] 后台进程已启动，PID={proc_bg.pid}，命令={command!r}")

        # 记录到全局进程追踪字典（供 process_tools 使用）
        try:
            from tools.process_tools import PROCESSES
            PROCESSES[proc_bg.pid] = {
                "command": command,
                "process": proc_bg,
                "stdout_file": stdout_path,
                "stderr_file": stderr_path,
                "start_time": time.time() if 'time' in dir() else __import__('time').time(),
            }
            logger.debug(f"[shell_runner] 已追踪后台进程 PID={proc_bg.pid}")
        except ImportError:
            logger.warning("[shell_runner] 无法导入 process_tools，进程将不被追踪")

        return ToolResult(
            success=True,
            data=f"后台进程已启动，PID={proc_bg.pid}，命令：{command}\n可使用 process_output(pid={proc_bg.pid}) 查看输出，process_kill(pid={proc_bg.pid}) 终止进程"
        )

    try:
        # 解析命令为 token 列表（shlex.split 正确处理引号）
        cmd_parts = shlex.split(command)

        # asyncio.create_subprocess_exec：创建异步子进程
        # *cmd_parts 把命令列表展开为位置参数（更安全，避免 shell 注入）
        # stdout/stderr=PIPE：捕获输出，不打印到控制台
        # cwd=resolved_cwd：在指定工作目录下执行（Upgrade17 新增 workdir 支持）
        proc = await asyncio.create_subprocess_exec(
            *cmd_parts,
            stdout=asyncio.subprocess.PIPE,   # 捕获标准输出
            stderr=asyncio.subprocess.PIPE,   # 捕获标准错误输出
            cwd=resolved_cwd,                 # 工作目录（None 表示继承当前目录）
        )

        # await communicate()：等待子进程结束，收集 stdout 和 stderr
        # timeout 超时后会抛出 asyncio.TimeoutError
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(),
            timeout=COMMAND_TIMEOUT_SECONDS,   # 超过 30 秒强制终止
        )

        # 解码输出：bytes → str，errors='replace' 遇到乱码用 ? 替代
        stdout_str = stdout.decode("utf-8", errors="replace").strip()
        stderr_str = stderr.decode("utf-8", errors="replace").strip()

        # 构建多段返回结果，LLM 能清晰看到 stdout、stderr、退出码三部分
        output_parts = []

        # 只有 stdout 不为空时才加入输出
        if stdout_str:
            output_parts.append(f"[stdout]\n{stdout_str}")

        # 只有 stderr 不为空时才加入（某些程序把正常信息写到 stderr，不一定是错误）
        if stderr_str:
            output_parts.append(f"[stderr]\n{stderr_str}")

        # 退出码始终包含：0 表示成功，非 0 通常表示出错
        output_parts.append(f"[退出码] {proc.returncode}")

        # 用换行分隔各部分拼成最终字符串
        output = "\n".join(output_parts)

        # Upgrade06：返回 ToolResult 统一格式
        return ToolResult(
            success=(proc.returncode == 0),  # 退出码 0 表示成功
            data=output,  # 使用 data 字段存储输出内容
            error=None if proc.returncode == 0 else {"code": "EXIT_ERROR", "message": f"退出码：{proc.returncode}"}
        )

    except asyncio.TimeoutError:
        # 超时：强制终止子进程，返回超时错误
        proc.kill()   # 发送 SIGKILL，强制终止子进程，防止它继续在后台运行
        return ToolResult(
            success=False,
            error={"code": "TIMEOUT", "message": f"错误：命令执行超时（超过 {COMMAND_TIMEOUT_SECONDS} 秒），已强制终止"}
        )

    except Exception as e:
        # 捕获其他意外错误（如 cwd 不存在、权限拒绝等），防止工具调用崩溃
        return ToolResult(
            success=False,
            error={"code": "EXECUTION_ERROR", "message": f"错误：命令执行失败：{e}"}
        )


# ── Upgrade05 新增：trust_command 工具 ────────────────────────────────────────

async def trust_command_handler(args: dict, base_dir: str = "") -> str:
    """
    工具：trust_command
    功能：将指定命令追加到运行时信任白名单（本进程内有效，重启归零）
    参数：
      - command (str)：要信任的命令名，如 "git"、"npm"
      - reason  (str)：信任原因（可选，记录日志用）

    返回：JSON 字符串，包含操作结果信息
    """
    command: str = args.get("command", "").strip()  # 取出命令名，去除两端空白
    reason:  str = args.get("reason", "（未说明）")  # 取出信任原因，默认为未说明

    if not command:
        # command 为空时直接返回错误，不做任何变更
        return json.dumps(
            {"success": False, "error": "命令名不能为空"},
            ensure_ascii=False,  # 允许中文直接输出，不转义
        )

    trust_add(command)  # 调用 config_loader 的 trust_add，追加到运行时白名单

    # 构建成功结果（JSON 格式，LLM 能清晰读取）
    result = {
        "success": True,                           # 标记操作成功
        "trusted_command": command,                 # 已信任的命令名
        "reason": reason,                           # 信任原因
        "note": "此信任仅在当前进程内有效，重启后归零",  # 提示用户：临时信任，不持久
    }
    return json.dumps(result, ensure_ascii=False)  # 返回 JSON 字符串


# ── 兼容旧版 run_shell_handler ─────────────────────────────────────────────
# Upgrade06：保留旧版函数签名，但内部调用新版 execute_shell_handler

async def run_shell_handler(args: dict, base_dir: str, context: dict = None) -> str:
    """
    Shell 命令执行函数，返回字符串格式结果。
    内部调用 execute_shell_handler，通过 context 获取 gateway 和 session_id。
    有 gateway 时走弹窗审批流程，无 gateway 时降级到文字提示兜底。
    """
    # 从 context 提取 gateway 和 session_id（由 tool_registry 传入）
    gateway = None
    session_id = ""
    if context:
        gateway = context.get("gateway")
        session_id = context.get("session_key", "") or context.get("session_id", "")
    result = await execute_shell_handler(args, gateway=gateway, session_id=session_id)

    # 把 ToolResult 转回字符串格式（兼容旧代码）
    if result.success:
        return result.data if result.data else "命令执行成功（无输出）"
    else:
        error_msg = result.error.get("message", "未知错误") if result.error else "未知错误"
        return f"错误：{error_msg}"
