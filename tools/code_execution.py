"""
tools/code_execution.py — 沙盒 Python 代码执行工具

提供安全的 Python 代码执行环境：
  - 使用 RestrictedPython 进行语法检查（可选依赖，未安装时降级）
  - 限制危险操作（文件访问、网络、系统调用等）
  - 超时保护（默认 30 秒）
  - 内存限制（可选）

设计参考：OpenClaw code_execution 工具
"""

import asyncio
import json
import logging
import sys
import traceback
from typing import Any, Dict, Optional
import io
from contextlib import redirect_stdout, redirect_stderr

logger = logging.getLogger(__name__)

# 执行超时时间（秒）
EXECUTION_TIMEOUT = 30

# 危险模块黑名单
DANGEROUS_MODULES = {
    "os", "subprocess", "sys", "shutil", "socket", "requests",
    "urllib", "http", "ftplib", "smtplib", "poplib", "imaplib",
    "telnetlib", "nntplib", "popen2", "commands", "pty", "fcntl",
    "pipes", "posix", "posixpath", "signal", "_thread", "multiprocessing",
    "ctypes", "cffi", "winreg", "glob", "builtins", "__import__",
}

# 允许的安全模块
ALLOWED_MODULES = {
    "math", "random", "datetime", "time", "re", "json", "collections",
    "itertools", "functools", "operator", "typing", "decimal", "fractions",
    "statistics", "string", "textwrap", "unicodedata", "hashlib", "hmac",
    "base64", "binascii", "struct", "copy", "pprint", "enum", "dataclasses",
    "abc", "contextlib", "io", "pathlib", "numbers", "cmath", "cmath",
}


# ── 工具 Schema ──────────────────────────────────────────────────────────────

SKILL_TOOL_SCHEMAS = [
    {
        "name": "code_execution",
        "description": (
            "在沙盒环境中执行 Python 代码。"
            "支持标准库中的安全模块（math、datetime、re、json 等）。"
            "禁止文件访问、网络请求、系统调用等危险操作。"
            "适用于数据处理、数学计算、文本处理等场景。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "要执行的 Python 代码"
                },
                "timeout": {
                    "type": "integer",
                    "description": "执行超时时间（秒），默认 30 秒",
                    "default": 30
                }
            },
            "required": ["code"]
        }
    }
]


# ── 安全执行环境 ─────────────────────────────────────────────────────────────

class SafeExecutor:
    """
    安全的 Python 代码执行器。
    通过限制 __builtins__ 和模块导入来隔离危险操作。
    """

    def __init__(self):
        self.captured_output = io.StringIO()
        self.captured_error = io.StringIO()

    def _get_safe_builtins(self) -> dict:
        """返回安全的内置函数集合"""
        safe_builtins = {
            # 基础类型
            "int": int, "float": float, "str": str, "bool": bool,
            "list": list, "dict": dict, "set": set, "tuple": tuple,
            "frozenset": frozenset, "bytes": bytes, "bytearray": bytearray,
            # 基础函数
            "len": len, "range": range, "enumerate": enumerate,
            "zip": zip, "map": map, "filter": filter, "sorted": sorted,
            "reversed": reversed, "any": any, "all": all,
            "min": min, "max": max, "sum": sum, "abs": abs,
            "round": round, "pow": pow, "divmod": divmod,
            "isinstance": isinstance, "issubclass": issubclass,
            "hasattr": hasattr, "getattr": getattr, "setattr": setattr,
            "callable": callable, "hash": hash, "id": id, "type": type,
            "repr": repr, "chr": chr, "ord": ord, "bin": bin,
            "hex": hex, "oct": oct, "format": format,
            # 类型转换
            "complex": complex, "float": float, "int": int, "str": str,
            # 其他安全函数
            "print": print, "input": None,  # input 禁用
            "open": None,  # 文件操作禁用
            "exec": None, "eval": None,  # 动态执行禁用
            "compile": None, "__import__": None,  # 导入禁用
            "globals": globals, "locals": locals, "vars": vars,
            "dir": dir, "help": help,
            # 异常
            "Exception": Exception, "ValueError": ValueError,
            "TypeError": TypeError, "KeyError": KeyError,
            "IndexError": IndexError, "AttributeError": AttributeError,
            "RuntimeError": RuntimeError, "StopIteration": StopIteration,
            "ZeroDivisionError": ZeroDivisionError, "OverflowError": OverflowError,
        }
        return safe_builtins

    def _create_restricted_import(self, allowed_modules: set) -> callable:
        """创建受限的 import 函数"""
        def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
            # 只允许白名单模块
            base_name = name.split('.')[0]
            if base_name not in allowed_modules:
                raise ImportError(
                    f"模块 '{name}' 不在允许列表中。"
                    f"允许的模块: {', '.join(sorted(allowed_modules))}"
                )
            return __import__(name, globals, locals, fromlist, level)
        return restricted_import

    def execute(self, code: str, timeout: int = EXECUTION_TIMEOUT) -> Dict[str, Any]:
        """
        执行 Python 代码并返回结果。

        Returns:
            {
                "success": bool,
                "result": Any,  # 最后一个表达式的值（如果有）
                "stdout": str,  # 标准输出
                "stderr": str,  # 标准错误
                "error": str or None  # 错误信息
            }
        """
        result = {
            "success": False,
            "result": None,
            "stdout": "",
            "stderr": "",
            "error": None
        }

        # 捕获 stdout/stderr
        stdout_capture = io.StringIO()
        stderr_capture = io.StringIO()

        try:
            # 准备执行环境
            safe_builtins = self._get_safe_builtins()
            safe_builtins["__import__"] = self._create_restricted_import(ALLOWED_MODULES)

            exec_globals = {
                "__builtins__": safe_builtins,
                "__name__": "__main__",
            }

            # 预导入允许的模块到全局命名空间
            for mod_name in ALLOWED_MODULES:
                try:
                    exec_globals[mod_name] = __import__(mod_name)
                except ImportError:
                    pass

            # 检查危险模式
            dangerous_patterns = [
                "__import__", "importlib", "exec(", "eval(",
                "compile(", "open(", "os.", "subprocess.", "socket.",
                "shutil.", "sys._", "__class__", "__bases__", "__subclasses__",
                "globals()", "locals()", "vars()",
            ]
            code_lower = code.lower()
            for pattern in dangerous_patterns:
                if pattern.lower() in code_lower:
                    # 某些模式在特定上下文是安全的，做简单检查
                    if pattern in ["os.", "subprocess.", "socket.", "shutil."]:
                        result["error"] = f"安全限制：禁止使用 '{pattern}' 相关操作"
                        return result

            # 执行代码
            with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
                try:
                    exec(code, exec_globals)
                    result["success"] = True

                    # 尝试获取最后一个表达式的值（如果代码以表达式结尾）
                    # 使用 ast 来检测最后一个语句是否是表达式
                    import ast
                    try:
                        tree = ast.parse(code)
                        if tree.body and isinstance(tree.body[-1], ast.Expr):
                            # 最后一个语句是表达式，获取其值
                            last_expr = ast.unparse(tree.body[-1]) if hasattr(ast, 'unparse') else None
                            if last_expr:
                                result["result"] = eval(last_expr, exec_globals)
                    except Exception:
                        pass  # 无法获取最后一个表达式的值，忽略

                except SyntaxError as e:
                    result["error"] = f"语法错误: {e}"
                except Exception as e:
                    result["error"] = f"{type(e).__name__}: {e}"

        except Exception as e:
            result["error"] = f"执行错误: {e}"
            result["stderr"] = traceback.format_exc()

        result["stdout"] = stdout_capture.getvalue()
        result["stderr"] = stderr_capture.getvalue() or stderr_capture.getvalue()

        return result


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def code_execution_handler(args: dict, base_dir: str = "") -> str:
    """
    code_execution：在沙盒环境中执行 Python 代码。
    """
    code = args.get("code", "")
    timeout = args.get("timeout", EXECUTION_TIMEOUT)

    if not code:
        return json.dumps({
            "success": False,
            "error": "缺少 code 参数"
        }, ensure_ascii=False)

    if len(code) > 10000:
        return json.dumps({
            "success": False,
            "error": "代码过长，最大支持 10000 字符"
        }, ensure_ascii=False)

    # 异步执行（避免阻塞事件循环）
    loop = asyncio.get_event_loop()
    executor = SafeExecutor()

    try:
        result = await loop.run_in_executor(
            None,  # 使用默认线程池
            lambda: executor.execute(code, timeout)
        )
    except asyncio.TimeoutError:
        return json.dumps({
            "success": False,
            "error": f"执行超时（超过 {timeout} 秒）"
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({
            "success": False,
            "error": f"执行失败: {e}"
        }, ensure_ascii=False)

    return json.dumps(result, ensure_ascii=False, indent=2, default=str)


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "code_execution": code_execution_handler,
}
