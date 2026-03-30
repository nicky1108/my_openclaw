"""
skills/apple-reminders/tools.py — Apple 提醒事项管理

通过 AppleScript 操作 macOS 提醒事项应用。
"""

import asyncio
import logging
import platform
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


def _check_macos() -> bool:
    """检查是否为 macOS"""
    return platform.system() == "Darwin"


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


async def reminders_list_handler(params: dict) -> dict:
    """列出提醒事项"""
    list_name = params.get("list")
    show_completed = params.get("show_completed", False)

    # 构建脚本
    if list_name:
        list_name = list_name.replace('"', '\\"')
        script = f'''
        tell application "Reminders"
            tell list "{list_name}"
                set reminderList to {{}}
                repeat with eachReminder in reminders
                    set reminderName to name of eachReminder
                    set reminderCompleted to completed of eachReminder as string
                    set reminderDue to due date of eachReminder as string
                    set end of reminderList to reminderName & "|||" & reminderCompleted & "|||" & reminderDue
                end repeat
                return reminderList as string
            end tell
        end tell
        '''
    else:
        script = '''
        tell application "Reminders"
            set reminderList to {}
            repeat with eachList in lists
                set listName to name of eachList
                repeat with eachReminder in reminders of eachList
                    set reminderName to name of eachReminder
                    set reminderCompleted to completed of eachReminder as string
                    set reminderDue to due date of eachReminder as string
                    set end of reminderList to listName & ":::" & reminderName & "|||" & reminderCompleted & "|||" & reminderDue
                end repeat
            end repeat
            return reminderList as string
        end tell
        '''

    success, output = await _run_applescript(script)

    if not success:
        return {"success": False, "error": output}

    reminders = []
    if output:
        for line in output.split(", "):
            if list_name:
                parts = line.split("|||")
                if parts[0]:
                    completed = parts[1].strip() == "true" if len(parts) > 1 else False
                    if show_completed or not completed:
                        reminders.append({
                            "name": parts[0].strip(),
                            "completed": completed,
                            "due_date": parts[2].strip() if len(parts) > 2 and parts[2].strip() != "missing value" else None
                        })
            else:
                if ":::" in line:
                    list_part, reminder_part = line.split(":::", 1)
                    parts = reminder_part.split("|||")
                    if parts[0]:
                        completed = parts[1].strip() == "true" if len(parts) > 1 else False
                        if show_completed or not completed:
                            reminders.append({
                                "list": list_part.strip(),
                                "name": parts[0].strip(),
                                "completed": completed,
                                "due_date": parts[2].strip() if len(parts) > 2 and parts[2].strip() != "missing value" else None
                            })

    return {
        "success": True,
        "data": {
            "reminders": reminders,
            "count": len(reminders)
        }
    }


async def reminders_create_handler(params: dict) -> dict:
    """创建提醒事项"""
    name = params.get("name")
    list_name = params.get("list", "Reminders")  # 默认列表
    due_date = params.get("due_date")
    notes = params.get("notes")
    priority = params.get("priority", 0)  # 0=none, 1=low, 2=medium, 3=high

    if not name:
        return {"success": False, "error": "缺少提醒事项名称 (name)"}

    # 转义引号
    name = name.replace('"', '\\"')
    list_name = list_name.replace('"', '\\"')

    # 构建属性
    props = f'name:"{name}"'
    if notes:
        notes = notes.replace('"', '\\"').replace("\n", "\\n")
        props += f', body:"{notes}"'

    # 优先级映射
    priority_map = {0: 0, 1: 9, 2: 5, 3: 1}  # AppleScript 使用 1=high, 5=medium, 9=low, 0=none
    props += f', priority:{priority_map.get(priority, 0)}'

    # 处理截止日期
    if due_date:
        try:
            # 解析日期格式
            dt = datetime.strptime(due_date, "%Y-%m-%d %H:%M")
            date_str = dt.strftime('%B %d, %Y %I:%M:%S %p')
            props += f', due date:date "{date_str}"'
        except ValueError:
            try:
                dt = datetime.strptime(due_date, "%Y-%m-%d")
                date_str = dt.strftime('%B %d, %Y')
                props += f', due date:date "{date_str}"'
            except ValueError:
                pass

    script = f'''
    tell application "Reminders"
        tell list "{list_name}"
            make new reminder with properties {{{props}}}
        end tell
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        # 如果列表不存在，尝试创建
        if "can't get" in output.lower() or "not found" in output.lower():
            create_list_script = f'''
            tell application "Reminders"
                make new list with properties {{name:"{list_name}"}}
                tell list "{list_name}"
                    make new reminder with properties {{{props}}}
                end tell
            end tell
            '''
            success, output = await _run_applescript(create_list_script)
            if not success:
                return {"success": False, "error": output}
        else:
            return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "name": name.replace('\\"', '"'),
            "list": list_name.replace('\\"', '"'),
            "created": True,
            "message": f"提醒事项已创建: {name.replace('\\"', '"')}"
        }
    }


async def reminders_complete_handler(params: dict) -> dict:
    """完成提醒事项"""
    name = params.get("name")
    list_name = params.get("list")

    if not name:
        return {"success": False, "error": "缺少提醒事项名称 (name)"}

    name = name.replace('"', '\\"')

    if list_name:
        list_name = list_name.replace('"', '\\"')
        script = f'''
        tell application "Reminders"
            tell list "{list_name}"
                set targetReminder to first reminder whose name is "{name}"
                set completed of targetReminder to true
            end tell
        end tell
        '''
    else:
        script = f'''
        tell application "Reminders"
            repeat with eachList in lists
                try
                    set targetReminder to first reminder of eachList whose name is "{name}"
                    set completed of targetReminder to true
                    exit repeat
                end try
            end repeat
        end tell
        '''

    success, output = await _run_applescript(script)

    if not success:
        if "can't get" in output.lower():
            return {"success": False, "error": f"提醒事项不存在: {name.replace('\\"', '"')}"}
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "name": name.replace('\\"', '"'),
            "completed": True,
            "message": f"提醒事项已完成: {name.replace('\\"', '"')}"
        }
    }


async def reminders_delete_handler(params: dict) -> dict:
    """删除提醒事项"""
    name = params.get("name")
    list_name = params.get("list")

    if not name:
        return {"success": False, "error": "缺少提醒事项名称 (name)"}

    name = name.replace('"', '\\"')

    if list_name:
        list_name = list_name.replace('"', '\\"')
        script = f'''
        tell application "Reminders"
            tell list "{list_name}"
                set targetReminder to first reminder whose name is "{name}"
                delete targetReminder
            end tell
        end tell
        '''
    else:
        script = f'''
        tell application "Reminders"
            repeat with eachList in lists
                try
                    set targetReminder to first reminder of eachList whose name is "{name}"
                    delete targetReminder
                    exit repeat
                end try
            end repeat
        end tell
        '''

    success, output = await _run_applescript(script)

    if not success:
        if "can't get" in output.lower():
            return {"success": False, "error": f"提醒事项不存在: {name.replace('\\"', '"')}"}
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "name": name.replace('\\"', '"'),
            "deleted": True,
            "message": f"提醒事项已删除: {name.replace('\\"', '"')}"
        }
    }


async def reminders_lists_handler(params: dict) -> dict:
    """列出所有提醒列表"""
    script = '''
    tell application "Reminders"
        set listNames to {}
        repeat with eachList in lists
            set end of listNames to name of eachList
        end repeat
        return listNames as string
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        return {"success": False, "error": output}

    lists = []
    if output:
        for name in output.split(", "):
            if name.strip():
                lists.append({"name": name.strip()})

    return {
        "success": True,
        "data": {
            "lists": lists,
            "count": len(lists)
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "reminders_list": reminders_list_handler,
    "reminders_create": reminders_create_handler,
    "reminders_complete": reminders_complete_handler,
    "reminders_delete": reminders_delete_handler,
    "reminders_lists": reminders_lists_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "reminders_list",
        "description": "列出提醒事项。",
        "parameters": {
            "properties": {
                "list": {"type": "string", "description": "限定特定列表（可选）"},
                "show_completed": {"type": "boolean", "description": "是否显示已完成（默认 false）"}
            },
            "required": []
        }
    },
    {
        "name": "reminders_create",
        "description": "创建新提醒事项。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "提醒事项名称"},
                "list": {"type": "string", "description": "所属列表（默认 Reminders）"},
                "due_date": {"type": "string", "description": "截止日期，格式 YYYY-MM-DD 或 YYYY-MM-DD HH:MM"},
                "notes": {"type": "string", "description": "备注内容"},
                "priority": {"type": "integer", "description": "优先级 0-3（0=无，1=低，2=中，3=高）"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "reminders_complete",
        "description": "完成提醒事项。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "提醒事项名称"},
                "list": {"type": "string", "description": "所属列表（可选）"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "reminders_delete",
        "description": "删除提醒事项。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "提醒事项名称"},
                "list": {"type": "string", "description": "所属列表（可选）"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "reminders_lists",
        "description": "列出所有提醒列表。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
