"""
skills/tmux/tools.py — 终端会话管理工具

封装 tmux CLI，实现会话创建、管理、命令发送等功能。
"""

import asyncio
import logging
import shutil
from typing import Optional

logger = logging.getLogger(__name__)


async def _run_tmux(*args: str) -> tuple[bool, str]:
    """执行 tmux 命令"""
    if not shutil.which("tmux"):
        return False, "tmux 未安装。请运行: brew install tmux (macOS) 或 apt install tmux (Linux)"

    proc = await asyncio.create_subprocess_exec(
        "tmux", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await proc.communicate()

    output = stdout.decode().strip()
    error = stderr.decode().strip()

    if proc.returncode != 0 and error:
        return False, error
    return True, output or error


async def tmux_list_sessions_handler(params: dict) -> dict:
    """列出所有 tmux 会话"""
    success, output = await _run_tmux("list-sessions", "-F", "#{session_name}:#{session_windows} windows#{?session_attached,(attached),}")

    if not success:
        if "no server running" in output.lower() or "no sessions" in output.lower():
            return {
                "success": True,
                "data": {
                    "sessions": [],
                    "message": "没有活动的 tmux 会话"
                }
            }
        return {"success": False, "error": output}

    sessions = []
    for line in output.strip().split("\n"):
        if line:
            parts = line.split(":", 1)
            sessions.append({
                "name": parts[0],
                "info": parts[1] if len(parts) > 1 else ""
            })

    return {
        "success": True,
        "data": {
            "sessions": sessions,
            "count": len(sessions)
        }
    }


async def tmux_new_session_handler(params: dict) -> dict:
    """创建新的 tmux 会话"""
    name = params.get("name")
    command = params.get("command")
    detached = params.get("detached", True)

    if not name:
        return {"success": False, "error": "缺少会话名称 (name)"}

    args = ["new-session", "-s", name]

    if detached:
        args.append("-d")  # detached 模式

    if command:
        args.append(command)

    success, output = await _run_tmux(*args)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "session": name,
            "message": f"会话 '{name}' 创建成功",
            "detached": detached
        }
    }


async def tmux_send_keys_handler(params: dict) -> dict:
    """向 tmux 会话发送按键/命令"""
    session = params.get("session")
    keys = params.get("keys")
    enter = params.get("enter", True)

    if not session:
        return {"success": False, "error": "缺少会话名称 (session)"}
    if not keys:
        return {"success": False, "error": "缺少按键/命令 (keys)"}

    args = ["send-keys", "-t", session, keys]

    # 处理特殊按键
    special_keys = {
        "Ctrl+C": "C-c",
        "Ctrl+D": "C-d",
        "Ctrl+Z": "C-z",
        "Ctrl+L": "C-l",
        "Enter": "Enter",
        "Up": "Up",
        "Down": "Down",
        "Left": "Left",
        "Right": "Right",
    }

    if keys in special_keys:
        args = ["send-keys", "-t", session, special_keys[keys]]
    elif enter:
        args.append("Enter")

    success, output = await _run_tmux(*args)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "session": session,
            "keys": keys,
            "message": f"已向会话 '{session}' 发送: {keys}"
        }
    }


async def tmux_capture_pane_handler(params: dict) -> dict:
    """捕获 tmux 会话当前屏幕输出"""
    session = params.get("session")
    lines = params.get("lines", 100)

    if not session:
        return {"success": False, "error": "缺少会话名称 (session)"}

    args = ["capture-pane", "-t", session, "-p", "-S", f"-{lines}"]

    success, output = await _run_tmux(*args)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "session": session,
            "output": output,
            "lines_captured": len(output.split("\n")) if output else 0
        }
    }


async def tmux_kill_session_handler(params: dict) -> dict:
    """关闭 tmux 会话"""
    session = params.get("session")

    if not session:
        return {"success": False, "error": "缺少会话名称 (session)"}

    success, output = await _run_tmux("kill-session", "-t", session)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "session": session,
            "message": f"会话 '{session}' 已关闭"
        }
    }


async def tmux_has_session_handler(params: dict) -> dict:
    """检查会话是否存在"""
    session = params.get("session")

    if not session:
        return {"success": False, "error": "缺少会话名称 (session)"}

    success, _ = await _run_tmux("has-session", "-t", session)

    return {
        "success": True,
        "data": {
            "session": session,
            "exists": success
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "tmux_list_sessions": tmux_list_sessions_handler,
    "tmux_new_session": tmux_new_session_handler,
    "tmux_send_keys": tmux_send_keys_handler,
    "tmux_capture_pane": tmux_capture_pane_handler,
    "tmux_kill_session": tmux_kill_session_handler,
    "tmux_has_session": tmux_has_session_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "tmux_list_sessions",
        "description": "列出所有 tmux 会话。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "tmux_new_session",
        "description": "创建新的 tmux 会话，可选择在其中执行命令。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "会话名称"},
                "command": {"type": "string", "description": "会话中执行的命令（可选）"},
                "detached": {"type": "boolean", "description": "是否在后台运行（默认 true）"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "tmux_send_keys",
        "description": "向 tmux 会话发送按键或命令。",
        "parameters": {
            "properties": {
                "session": {"type": "string", "description": "目标会话名称"},
                "keys": {"type": "string", "description": "按键或命令，支持 Ctrl+C/D/Z/L、Enter、方向键等"},
                "enter": {"type": "boolean", "description": "是否自动添加 Enter（默认 true）"}
            },
            "required": ["session", "keys"]
        }
    },
    {
        "name": "tmux_capture_pane",
        "description": "捕获 tmux 会话当前屏幕输出。",
        "parameters": {
            "properties": {
                "session": {"type": "string", "description": "会话名称"},
                "lines": {"type": "integer", "description": "捕获的行数（默认 100）"}
            },
            "required": ["session"]
        }
    },
    {
        "name": "tmux_kill_session",
        "description": "关闭指定的 tmux 会话。",
        "parameters": {
            "properties": {
                "session": {"type": "string", "description": "要关闭的会话名称"}
            },
            "required": ["session"]
        }
    },
    {
        "name": "tmux_has_session",
        "description": "检查指定会话是否存在。",
        "parameters": {
            "properties": {
                "session": {"type": "string", "description": "会话名称"}
            },
            "required": ["session"]
        }
    },
]
