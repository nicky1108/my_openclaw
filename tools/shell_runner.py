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
"""

import subprocess  # Python 标准库：运行外部进程，捕获 stdout / stderr
import shlex       # Python 标准库：正确解析 shell 命令行（处理引号、转义等）
import re          # Python 标准库：正则表达式，用于危险模式匹配

# ── 第一层安全：白名单 ──────────────────────────────────────────────────────
# 只有这些命令可以自动执行，无需用户逐次审批
# 原则：只读操作、无副作用的系统查询、文本处理工具
# 来源：参考 OpenClaw DEFAULT_SAFE_BINS，适当扩充以覆盖常见开发需求
SAFE_COMMANDS = {
    # 文件与目录查看（只读，不修改任何内容）
    "ls",    # 列出目录内容
    "pwd",   # 打印当前工作目录
    "cat",   # 打印文件内容
    "head",  # 打印文件前 N 行
    "tail",  # 打印文件后 N 行
    "wc",    # 统计行数 / 字数 / 字节数
    "find",  # 在目录树中查找文件
    "grep",  # 在文件中搜索文本
    "echo",  # 打印字符串（注意：echo 本身无副作用）
    # 文本处理（流式处理，不修改原文件）
    "cut",   # 按列截取文本
    "uniq",  # 去除相邻重复行
    "tr",    # 字符替换/删除
    "sort",  # 排序文本行
    "awk",   # 文本提取与处理
    "sed",   # 流式文本编辑（查看用法，配合 -n 不修改文件）
    # Python 解释器（允许运行脚本，Step 08 信任范围内）
    "python",   # Python 2 兼容入口
    "python3",  # Python 3 入口
    # 系统状态查询（只读）
    "date",    # 当前日期时间
    "whoami",  # 当前用户名
    "uname",   # 系统信息
    "df",      # 磁盘使用情况
    "du",      # 目录大小
    "env",     # 环境变量列表
}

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
    r"\bcurl\b",     # curl 网络请求，可上传数据或下载恶意脚本
    r"\bwget\b",     # wget 同上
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


def run_shell_handler(args: dict, base_dir: str) -> str:
    """
    执行 shell 命令，返回执行结果字符串。

    参数（来自 LLM 的 args dict）：
        command: 要执行的 shell 命令字符串
        cwd:     命令的工作目录（可选，默认使用 base_dir）

    返回：包含 [stdout] / [stderr] / [退出码] 的结果字符串，或错误描述
    """
    # 从 args 取 command，strip() 去除首尾空白
    command = args.get("command", "").strip()
    if not command:
        return "错误：缺少 command 参数"

    # ── 第二层：危险模式检查（优先级最高，直接拒绝）──────────────────────
    if _is_dangerous(command):
        return (
            f"拒绝执行：命令 '{command}' 匹配了危险模式（如删除、权限提升、网络操作等），"
            f"此类命令不被允许执行。"
        )

    # ── 第一层：白名单检查 ────────────────────────────────────────────────
    base_cmd = _get_base_command(command)  # 提取命令名，如 "ls"
    if base_cmd not in SAFE_COMMANDS:
        # 不在白名单：当前简化实现返回「需要审批」提示
        # 真正的异步审批流程在 Step 11（HTTP Server）接入后再实现
        return (
            f"命令 '{command}' 不在自动执行白名单中，需要用户审批。\n"
            f"白名单命令：{', '.join(sorted(SAFE_COMMANDS))}\n"
            f"请告知用户：你需要执行 '{command}'，是否允许？"
        )

    # ── 确定工作目录：优先用 args 传入的 cwd，没有则用 base_dir ───────────
    cwd = args.get("cwd", base_dir)

    try:
        # subprocess.run 执行外部命令
        # shell=True：让命令经过 /bin/sh 解释，支持管道、通配符、环境变量等
        # capture_output=True：捕获 stdout 和 stderr（等价于 stdout=PIPE, stderr=PIPE）
        # text=True：输出以 str 形式返回，而非 bytes
        # cwd：设置命令的工作目录
        # timeout：超时后抛出 TimeoutExpired 异常，防止命令挂死
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=COMMAND_TIMEOUT_SECONDS,
        )

        # 构建多段返回结果，LLM 能清晰看到 stdout、stderr、退出码三部分
        output_parts = []

        # 只有 stdout 不为空时才加入输出（strip() 去掉末尾换行）
        if result.stdout.strip():
            output_parts.append(f"[stdout]\n{result.stdout.strip()}")

        # 只有 stderr 不为空时才加入（某些程序把正常信息写到 stderr，不一定是错误）
        if result.stderr.strip():
            output_parts.append(f"[stderr]\n{result.stderr.strip()}")

        # 退出码始终包含：0 表示成功，非 0 通常表示出错
        output_parts.append(f"[退出码] {result.returncode}")

        # 用换行分隔各部分拼成最终字符串
        return "\n".join(output_parts) if output_parts else f"命令执行完毕，无输出（退出码 {result.returncode}）"

    except subprocess.TimeoutExpired:
        # 命令运行超过 COMMAND_TIMEOUT_SECONDS 秒，被系统强制终止
        return f"错误：命令执行超时（超过 {COMMAND_TIMEOUT_SECONDS} 秒），已强制终止"

    except Exception as e:
        # 捕获其他意外错误（如 cwd 不存在、权限拒绝等），防止工具调用崩溃
        return f"错误：命令执行失败：{e}"
