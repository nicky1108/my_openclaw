"""
skills/raycast/tools.py — Raycast 快捷操作

通过 Raycast API 执行快捷命令。
"""

import asyncio
import json
import logging
import os
import platform
import subprocess
from typing import Optional

logger = logging.getLogger(__name__)


def _check_macos() -> bool:
    """检查是否为 macOS"""
    return platform.system() == "Darwin"


async def _run_raycast_api(method: str, params: dict = None) -> tuple[bool, dict]:
    """调用 Raycast API"""
    if not _check_macos():
        return False, {"error": "此 Skill 仅支持 macOS"}

    try:
        # Raycast 使用 AppleScript URI scheme
        # raycast://extensions/<author>/<extension>/<command>
        # 或使用 raycast CLI

        # 检查 raycast CLI
        raycast_path = shutil.which("raycast")
        if raycast_path:
            proc = await asyncio.create_subprocess_exec(
                raycast_path, method,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await proc.communicate()

            if stdout:
                try:
                    return True, json.loads(stdout.decode())
                except json.JSONDecodeError:
                    return True, {"output": stdout.decode()}
            return proc.returncode == 0, {}

        # 使用 AppleScript 调用 URL scheme
        return False, {"error": "Raycast CLI 未安装，请安装: npm install -g @raycast/api"}

    except Exception as e:
        return False, {"error": str(e)}


async def _run_applescript(script: str) -> tuple[bool, str]:
    """执行 AppleScript"""
    try:
        proc = await asyncio.create_subprocess_exec(
            "osascript", "-e", script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await proc.communicate()

        output = stdout.decode().strip()
        error = stderr.decode().strip()

        if proc.returncode != 0 and error:
            return False, error
        return True, output
    except Exception as e:
        return False, str(e)


# 导入 shutil
import shutil


async def raycast_run_handler(params: dict) -> dict:
    """执行 Raycast 命令"""
    command = params.get("command")
    arguments = params.get("arguments", {})

    if not command:
        return {"success": False, "error": "缺少命令名称 (command)"}

    # 构建 Raycast URL
    # raycast://extensions/author/extension/command?arguments
    if command.startswith("raycast://"):
        url = command
    else:
        # 常用内置命令映射
        built_in_commands = {
            "emoji": "raycast://extensions/raycast/emoji/search",
            "clipboard-history": "raycast://extensions/raycast/clipboard-history/clipboard-history",
            "calculator": "raycast://extensions/raycast/calculator/index",
            "window-management": "raycast://extensions/raycast/window-management/maximize",
            "snippets": "raycast://extensions/raycast/snippets/search-snippets",
            "system": "raycast://extensions/raycast/system/empty-trash",
        }

        if command in built_in_commands:
            url = built_in_commands[command]
        else:
            # 假设是扩展命令
            url = f"raycast://extensions/raycast/{command}/index"

    # 添加参数
    if arguments:
        query_string = "&".join(f"{k}={v}" for k, v in arguments.items())
        url += f"?{query_string}" if "?" not in url else f"&{query_string}"

    # 打开 URL
    script = f'''
    tell application "Raycast"
        open location "{url}"
    end tell
    '''

    # 如果 Raycast 没有运行，直接打开 URL
    success, output = await _run_applescript(script)
    if not success:
        # 使用 open 命令
        proc = await asyncio.create_subprocess_exec(
            "open", url,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        await proc.communicate()

    return {
        "success": True,
        "data": {
            "command": command,
            "executed": True,
            "url": url,
            "message": f"已执行命令: {command}"
        }
    }


async def raycast_clipboard_handler(params: dict) -> dict:
    """剪贴板操作"""
    action = params.get("action")  # get, set, history
    content = params.get("content")
    limit = params.get("limit", 10)

    if action == "get":
        # 获取剪贴板内容
        script = '''
        tell application "System Events"
            set theClipboard to the clipboard as text
        end tell
        '''
        success, output = await _run_applescript(script)
        if not success:
            return {"success": False, "error": output}

        return {
            "success": True,
            "data": {
                "content": output,
                "action": "get"
            }
        }

    elif action == "set":
        if not content:
            return {"success": False, "error": "缺少内容 (content)"}

        content = content.replace('"', '\\"').replace("\\", "\\\\")
        script = f'''
        tell application "System Events"
            set the clipboard to "{content}"
        end tell
        '''
        success, output = await _run_applescript(script)
        if not success:
            return {"success": False, "error": output}

        return {
            "success": True,
            "data": {
                "action": "set",
                "message": "已复制到剪贴板"
            }
        }

    elif action == "history":
        # 打开剪贴板历史
        url = "raycast://extensions/raycast/clipboard-history/clipboard-history"
        proc = await asyncio.create_subprocess_exec("open", url)
        await proc.communicate()

        return {
            "success": True,
            "data": {
                "action": "history",
                "message": "已打开剪贴板历史"
            }
        }

    else:
        return {"success": False, "error": f"未知操作: {action}。支持: get, set, history"}


async def raycast_window_handler(params: dict) -> dict:
    """窗口管理"""
    action = params.get("action")  # maximize, minimize, center, left-half, right-half, etc.

    if not action:
        return {"success": False, "error": "缺少窗口操作 (action)"}

    # 窗口管理命令映射
    window_actions = {
        "maximize": "maximize",
        "minimize": "minimize",
        "center": "center",
        "left-half": "left-half",
        "right-half": "right-half",
        "top-half": "top-half",
        "bottom-half": "bottom-half",
        "top-left": "top-left",
        "top-right": "top-right",
        "bottom-left": "bottom-left",
        "bottom-right": "bottom-right",
        "fullscreen": "toggle-fullscreen",
    }

    action_key = window_actions.get(action, action)

    url = f"raycast://extensions/raycast/window-management/{action_key}"

    proc = await asyncio.create_subprocess_exec(
        "open", url,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    await proc.communicate()

    return {
        "success": True,
        "data": {
            "action": action,
            "executed": True,
            "message": f"已执行窗口操作: {action}"
        }
    }


async def raycast_snippet_handler(params: dict) -> dict:
    """代码片段"""
    action = params.get("action", "list")  # list, search, insert
    query = params.get("query")
    name = params.get("name")

    if action == "list" or action == "search":
        url = "raycast://extensions/raycast/snippets/search-snippets"
        if query:
            url += f"?query={query}"

        proc = await asyncio.create_subprocess_exec("open", url)
        await proc.communicate()

        return {
            "success": True,
            "data": {
                "action": action,
                "query": query,
                "message": "已打开代码片段搜索"
            }
        }

    else:
        return {"success": False, "error": f"未知操作: {action}"}


async def raycast_search_handler(params: dict) -> dict:
    """快速搜索"""
    query = params.get("query", "")

    if not query:
        return {"success": False, "error": "缺少搜索关键词 (query)"}

    # 使用 Raycast 搜索
    script = f'''
    tell application "Raycast"
        open location "raycast://extensions/raycast/navigation/search?query={query}"
    end tell
    '''

    success, output = await _run_applescript(script)
    if not success:
        # 直接打开 Raycast
        proc = await asyncio.create_subprocess_exec(
            "open", f"raycast://extensions/raycast/navigation/search?query={query}"
        )
        await proc.communicate()

    return {
        "success": True,
        "data": {
            "query": query,
            "message": f"已搜索: {query}"
        }
    }


async def raycast_quicklink_handler(params: dict) -> dict:
    """执行快速链接"""
    name = params.get("name")
    arguments = params.get("arguments", {})

    if not name:
        return {"success": False, "error": "缺少快速链接名称 (name)"}

    # 构建参数
    query_string = ""
    if arguments:
        query_string = "?" + "&".join(f"{k}={v}" for k, v in arguments.items())

    # 打开快速链接
    url = f"raycast://extensions/raycast/quicklinks/{name}{query_string}"

    proc = await asyncio.create_subprocess_exec("open", url)
    await proc.communicate()

    return {
        "success": True,
        "data": {
            "name": name,
            "executed": True,
            "message": f"已执行快速链接: {name}"
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "raycast_run": raycast_run_handler,
    "raycast_clipboard": raycast_clipboard_handler,
    "raycast_window": raycast_window_handler,
    "raycast_snippet": raycast_snippet_handler,
    "raycast_search": raycast_search_handler,
    "raycast_quicklink": raycast_quicklink_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "raycast_run",
        "description": "执行 Raycast 命令。",
        "parameters": {
            "properties": {
                "command": {"type": "string", "description": "命令名称或 Raycast URL"},
                "arguments": {"type": "object", "description": "命令参数"}
            },
            "required": ["command"]
        }
    },
    {
        "name": "raycast_clipboard",
        "description": "剪贴板操作。",
        "parameters": {
            "properties": {
                "action": {"type": "string", "description": "操作类型：get/set/history"},
                "content": {"type": "string", "description": "要复制的内容（set 时需要）"},
                "limit": {"type": "integer", "description": "历史记录数量"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "raycast_window",
        "description": "窗口管理。",
        "parameters": {
            "properties": {
                "action": {"type": "string", "description": "操作：maximize/minimize/center/left-half/right-half 等"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "raycast_snippet",
        "description": "代码片段管理。",
        "parameters": {
            "properties": {
                "action": {"type": "string", "description": "操作：list/search"},
                "query": {"type": "string", "description": "搜索关键词"}
            },
            "required": []
        }
    },
    {
        "name": "raycast_search",
        "description": "快速搜索。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "raycast_quicklink",
        "description": "执行快速链接。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "快速链接名称"},
                "arguments": {"type": "object", "description": "参数"}
            },
            "required": ["name"]
        }
    },
]
