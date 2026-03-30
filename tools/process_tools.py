"""
tools/process_tools.py — 后台进程管理工具（OpenClaw process 工具对标）

提供 3 个工具：
  - process_list      列出所有后台进程（PID、命令、状态、运行时间）
  - process_output    获取进程的 stdout/stderr 输出
  - process_kill      终止指定的后台进程

设计要点：
  - 使用全局字典 PROCESSES 追踪所有通过 run_shell background=True 启动的进程
  - 支持 stdout/stderr 重定向到临时文件，便于后续读取输出
  - 进程状态：running / exited / killed / unknown
"""

import asyncio
import json
import logging
import os
import signal
import subprocess
import tempfile
import time
from typing import Optional, Dict, Any
from pathlib import Path

logger = logging.getLogger(__name__)

# ── 全局进程追踪字典 ───────────────────────────────────────────────────────
# 结构：{pid: {"command": str, "process": Popen, "stdout_file": str, "stderr_file": str, "start_time": float}}
PROCESSES: Dict[int, Dict[str, Any]] = {}


# ── 工具 Schema（供 ToolRegistry 注册用）─────────────────────────────────────

SKILL_TOOL_SCHEMAS = [
    {
        "name": "process_list",
        "description": "列出所有后台进程，显示 PID、命令、状态、运行时间。",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "process_output",
        "description": "获取指定进程的 stdout/stderr 输出内容。",
        "parameters": {
            "type": "object",
            "properties": {
                "pid": {
                    "type": "integer",
                    "description": "进程 PID"
                },
                "lines": {
                    "type": "integer",
                    "description": "返回最后 N 行输出（默认 100 行，-1 表示全部）",
                    "default": 100
                }
            },
            "required": ["pid"]
        }
    },
    {
        "name": "process_kill",
        "description": "终止指定的后台进程。",
        "parameters": {
            "type": "object",
            "properties": {
                "pid": {
                    "type": "integer",
                    "description": "要终止的进程 PID"
                },
                "force": {
                    "type": "boolean",
                    "description": "是否强制终止（SIGKILL），默认 false（SIGTERM）",
                    "default": False
                }
            },
            "required": ["pid"]
        }
    }
]


# ── 辅助函数 ────────────────────────────────────────────────────────────────

def _get_process_status(proc: subprocess.Popen) -> str:
    """获取进程状态：running / exited / killed / unknown"""
    returncode = proc.poll()
    if returncode is None:
        return "running"
    elif returncode < 0:
        # 负数返回码表示被信号终止
        return "killed"
    elif returncode == 0:
        return "exited"
    else:
        return "exited"


def _read_file_tail(filepath: str, lines: int = 100) -> str:
    """读取文件的最后 N 行"""
    if not filepath or not os.path.exists(filepath):
        return ""
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            if lines == -1:
                return f.read()
            all_lines = f.readlines()
            return "".join(all_lines[-lines:])
    except Exception as e:
        return f"[读取失败: {e}]"


def _cleanup_dead_processes():
    """清理已终止的进程记录（保留输出文件供后续读取）"""
    dead_pids = []
    for pid, info in PROCESSES.items():
        proc = info.get("process")
        if proc and proc.poll() is not None:
            # 进程已终止，标记为待清理（但保留输出文件）
            # 5 分钟后清理
            if time.time() - info.get("start_time", 0) > 300:
                dead_pids.append(pid)

    for pid in dead_pids:
        info = PROCESSES.pop(pid, {})
        # 清理临时文件
        for key in ["stdout_file", "stderr_file"]:
            filepath = info.get(key)
            if filepath and os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except Exception:
                    pass
        logger.debug(f"[process_tools] 已清理终止的进程记录 PID={pid}")


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def process_list_handler(args: dict, base_dir: str = "") -> str:
    """
    process_list：列出所有后台进程。
    返回 JSON 格式，包含进程列表和总数。
    """
    _cleanup_dead_processes()

    process_list = []
    for pid, info in PROCESSES.items():
        proc = info.get("process")
        if proc is None:
            continue

        status = _get_process_status(proc)
        runtime = time.time() - info.get("start_time", time.time())

        process_list.append({
            "pid": pid,
            "command": info.get("command", ""),
            "status": status,
            "returncode": proc.returncode,
            "runtime_seconds": round(runtime, 1),
            "has_stdout": bool(info.get("stdout_file")),
            "has_stderr": bool(info.get("stderr_file")),
        })

    result = {
        "success": True,
        "total": len(process_list),
        "processes": process_list,
        "note": "只显示通过 run_shell background=true 启动的进程"
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


async def process_output_handler(args: dict, base_dir: str = "") -> str:
    """
    process_output：获取指定进程的输出。
    """
    pid = args.get("pid")
    lines = args.get("lines", 100)

    if pid is None:
        return json.dumps({"success": False, "error": "缺少 pid 参数"}, ensure_ascii=False)

    if pid not in PROCESSES:
        return json.dumps({
            "success": False,
            "error": f"未找到 PID={pid} 的进程记录",
            "hint": "只能查看通过 run_shell background=true 启动的进程"
        }, ensure_ascii=False)

    info = PROCESSES[pid]
    proc = info.get("process")

    # 读取输出文件
    stdout_content = _read_file_tail(info.get("stdout_file", ""), lines)
    stderr_content = _read_file_tail(info.get("stderr_file", ""), lines)

    result = {
        "success": True,
        "pid": pid,
        "command": info.get("command", ""),
        "status": _get_process_status(proc) if proc else "unknown",
        "returncode": proc.returncode if proc else None,
        "stdout": stdout_content,
        "stderr": stderr_content,
        "lines_returned": lines
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


async def process_kill_handler(args: dict, base_dir: str = "") -> str:
    """
    process_kill：终止指定进程。
    """
    pid = args.get("pid")
    force = args.get("force", False)

    if pid is None:
        return json.dumps({"success": False, "error": "缺少 pid 参数"}, ensure_ascii=False)

    if pid not in PROCESSES:
        # 尝试直接终止系统进程
        try:
            os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
            return json.dumps({
                "success": True,
                "pid": pid,
                "action": "killed" if force else "terminated",
                "note": "进程不在追踪列表中，但已尝试直接发送信号"
            }, ensure_ascii=False)
        except ProcessLookupError:
            return json.dumps({"success": False, "error": f"PID={pid} 的进程不存在"}, ensure_ascii=False)
        except PermissionError:
            return json.dumps({"success": False, "error": f"无权限终止 PID={pid} 的进程"}, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"success": False, "error": f"终止进程失败: {e}"}, ensure_ascii=False)

    info = PROCESSES[pid]
    proc = info.get("process")

    if proc is None:
        return json.dumps({"success": False, "error": "进程对象无效"}, ensure_ascii=False)

    status = _get_process_status(proc)
    if status != "running":
        return json.dumps({
            "success": False,
            "error": f"进程已终止，状态: {status}, 退出码: {proc.returncode}"
        }, ensure_ascii=False)

    try:
        if force:
            proc.kill()  # SIGKILL
            action = "killed"
        else:
            proc.terminate()  # SIGTERM
            action = "terminated"

        # 等待进程实际终止（最多 5 秒）
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if not force:
                proc.kill()  # 强制终止
                action = "killed (after timeout)"

        result = {
            "success": True,
            "pid": pid,
            "command": info.get("command", ""),
            "action": action,
            "returncode": proc.returncode
        }
        return json.dumps(result, ensure_ascii=False, indent=2)

    except Exception as e:
        return json.dumps({"success": False, "error": f"终止进程失败: {e}"}, ensure_ascii=False)


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "process_list": process_list_handler,
    "process_output": process_output_handler,
    "process_kill": process_kill_handler,
}
