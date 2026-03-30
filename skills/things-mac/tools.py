"""
skills/things-mac/tools.py — Things 3 任务管理

通过 URL Scheme 操作 Things 应用。
"""

import asyncio
import logging
import platform
import subprocess
import urllib.parse
from typing import Optional

logger = logging.getLogger(__name__)


def _check_macos() -> bool:
    """检查是否为 macOS"""
    return platform.system() == "Darwin"


async def _open_url(url: str) -> tuple[bool, str]:
    """打开 URL"""
    if not _check_macos():
        return False, "此 Skill 仅支持 macOS"

    try:
        proc = await asyncio.create_subprocess_exec(
            "open", url,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        await proc.communicate()

        if proc.returncode != 0:
            return False, "无法打开 Things"
        return True, "OK"
    except Exception as e:
        return False, str(e)


async def _run_applescript(script: str) -> tuple[bool, str]:
    """执行 AppleScript"""
    if not _check_macos():
        return False, "此 Skill 仅支持 macOS"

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


async def things_add_todo_handler(params: dict) -> dict:
    """创建新任务"""
    title = params.get("title")
    notes = params.get("notes")
    when = params.get("when")  # today, tomorrow, evening, anytime, someday
    deadline = params.get("deadline")
    tags = params.get("tags")
    list_id = params.get("list_id")
    checklist = params.get("checklist", [])

    if not title:
        return {"success": False, "error": "缺少任务标题 (title)"}

    # 构建 URL
    url_parts = ["things:///add"]
    query_params = [("title", title)]

    if notes:
        query_params.append(("notes", notes))
    if when:
        query_params.append(("when", when))
    if deadline:
        query_params.append(("deadline", deadline))
    if tags:
        query_params.append(("tags", tags))
    if list_id:
        query_params.append(("list-id", list_id))
    if checklist:
        # checklist 使用 JSON 格式
        import json
        checklist_items = [f"- {item}" for item in checklist]
        query_params.append(("checklist", "\n".join(checklist_items)))

    # 编码 URL
    query_string = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in query_params)
    url = f"{url_parts[0]}?{query_string}"

    success, output = await _open_url(url)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "title": title,
            "created": True,
            "message": f"任务已创建: {title}"
        }
    }


async def things_add_project_handler(params: dict) -> dict:
    """创建新项目"""
    title = params.get("title")
    notes = params.get("notes")
    area = params.get("area")
    tags = params.get("tags")
    todos = params.get("todos", [])

    if not title:
        return {"success": False, "error": "缺少项目标题 (title)"}

    # 构建 URL
    query_params = [("title", title)]

    if notes:
        query_params.append(("notes", notes))
    if area:
        query_params.append(("area", area))
    if tags:
        query_params.append(("tags", tags))
    if todos:
        # 项目中的任务使用 to-do 参数
        for todo in todos:
            query_params.append(("to-do", todo))

    query_string = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in query_params)
    url = f"things:///add-project?{query_string}"

    success, output = await _open_url(url)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "title": title,
            "created": True,
            "message": f"项目已创建: {title}"
        }
    }


async def things_show_handler(params: dict) -> dict:
    """显示指定列表或项目"""
    list_name = params.get("list")  # inbox, today, upcoming, anytime, someday, logbook
    filter_query = params.get("filter")
    tags = params.get("tags")

    # 内置列表 ID
    list_ids = {
        "inbox": "inbox",
        "today": "today",
        "upcoming": "upcoming",
        "anytime": "anytime",
        "someday": "someday",
        "logbook": "logbook",
        "trash": "trash"
    }

    url = "things:///show"

    if list_name:
        list_id = list_ids.get(list_name.lower(), list_name)
        url += f"?id={urllib.parse.quote(list_id)}"
    elif filter_query:
        url += f"?filter={urllib.parse.quote(filter_query)}"
    elif tags:
        url += f"?tags={urllib.parse.quote(tags)}"

    success, output = await _open_url(url)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "shown": list_name or filter_query or tags or "default",
            "message": f"已打开: {list_name or filter_query or 'Things'}"
        }
    }


async def things_search_handler(params: dict) -> dict:
    """搜索任务"""
    query = params.get("query", "")

    if not query:
        return {"success": False, "error": "缺少搜索关键词 (query)"}

    # 使用 AppleScript 搜索
    query = query.replace('"', '\\"')
    script = '''
    tell application "Things3"
        set foundToDos to {}
        repeat with eachToDo in to dos
            set todoName to name of eachToDo
            if todoName contains "''' + query + '''" then
                set end of foundToDos to todoName
            end if
        end repeat
        return foundToDos as string
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        # 尝试使用 URL scheme 搜索
        url = f"things:///show?filter={urllib.parse.quote(query)}"
        success, _ = await _open_url(url)
        if success:
            return {
                "success": True,
                "data": {
                    "query": query,
                    "message": "已打开搜索结果",
                    "note": "AppleScript 不可用，使用 URL scheme 打开"
                }
            }
        return {"success": False, "error": output}

    results = []
    if output:
        for name in output.split(", "):
            if name.strip():
                results.append({"name": name.strip()})

    return {
        "success": True,
        "data": {
            "query": query,
            "results": results,
            "count": len(results)
        }
    }


async def things_tags_handler(params: dict) -> dict:
    """列出所有标签"""
    script = '''
    tell application "Things3"
        set tagNames to {}
        repeat with eachTag in tags
            set end of tagNames to name of eachTag
        end repeat
        return tagNames as string
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        return {
            "success": True,
            "data": {
                "tags": [],
                "message": "无法获取标签，请确保 Things 正在运行",
                "note": "可以通过 things:///show?tags=Tag名 查看标签"
            }
        }

    tags = []
    if output:
        for name in output.split(", "):
            if name.strip():
                tags.append({"name": name.strip()})

    return {
        "success": True,
        "data": {
            "tags": tags,
            "count": len(tags)
        }
    }


async def things_complete_handler(params: dict) -> dict:
    """完成任务"""
    title = params.get("title")

    if not title:
        return {"success": False, "error": "缺少任务标题 (title)"}

    title = title.replace('"', '\\"')
    script = f'''
    tell application "Things3"
        set targetToDo to first to do whose name is "{title}"
        set status of targetToDo to completed
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        if "can't get" in output.lower():
            return {"success": False, "error": f"任务不存在: {title.replace('\\"', '"')}"}
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "title": title.replace('\\"', '"'),
            "completed": True,
            "message": f"任务已完成: {title.replace('\\"', '"')}"
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "things_add_todo": things_add_todo_handler,
    "things_add_project": things_add_project_handler,
    "things_show": things_show_handler,
    "things_search": things_search_handler,
    "things_tags": things_tags_handler,
    "things_complete": things_complete_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "things_add_todo",
        "description": "创建新任务。",
        "parameters": {
            "properties": {
                "title": {"type": "string", "description": "任务标题"},
                "notes": {"type": "string", "description": "任务备注"},
                "when": {"type": "string", "description": "计划时间：today/tomorrow/evening/anytime/someday"},
                "deadline": {"type": "string", "description": "截止日期，格式 YYYY-MM-DD"},
                "tags": {"type": "string", "description": "标签，多个用逗号分隔"},
                "list_id": {"type": "string", "description": "所属列表/项目 ID"},
                "checklist": {"type": "array", "description": "检查项列表"}
            },
            "required": ["title"]
        }
    },
    {
        "name": "things_add_project",
        "description": "创建新项目。",
        "parameters": {
            "properties": {
                "title": {"type": "string", "description": "项目标题"},
                "notes": {"type": "string", "description": "项目备注"},
                "area": {"type": "string", "description": "所属区域"},
                "tags": {"type": "string", "description": "标签"},
                "todos": {"type": "array", "description": "项目中的任务列表"}
            },
            "required": ["title"]
        }
    },
    {
        "name": "things_show",
        "description": "显示指定列表或项目。",
        "parameters": {
            "properties": {
                "list": {"type": "string", "description": "列表名：inbox/today/upcoming/anytime/someday/logbook"},
                "filter": {"type": "string", "description": "过滤条件"},
                "tags": {"type": "string", "description": "按标签过滤"}
            },
            "required": []
        }
    },
    {
        "name": "things_search",
        "description": "搜索任务。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "things_tags",
        "description": "列出所有标签。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "things_complete",
        "description": "完成任务。",
        "parameters": {
            "properties": {
                "title": {"type": "string", "description": "任务标题"}
            },
            "required": ["title"]
        }
    },
]
