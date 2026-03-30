"""
skills/apple-notes/tools.py — Apple 备忘录管理

通过 AppleScript 操作 macOS 备忘录应用。
"""

import asyncio
import logging
import platform
import subprocess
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


async def notes_list_handler(params: dict) -> dict:
    """列出所有备忘录"""
    folder = params.get("folder")

    # AppleScript 获取所有备忘录
    script = '''
    tell application "Notes"
        set noteList to {}
        repeat with eachNote in notes
            set noteName to name of eachNote
            set noteModified to modification date of eachNote as string
            set noteFolder to name of container of eachNote
            set end of noteList to noteName & "|||" & noteModified & "|||" & noteFolder
        end repeat
        return noteList as string
    end tell
    '''

    if folder:
        script = f'''
        tell application "Notes"
            set noteList to {{}}
            repeat with eachNote in notes
                set noteFolder to name of container of eachNote
                if noteFolder is "{folder}" then
                    set noteName to name of eachNote
                    set noteModified to modification date of eachNote as string
                    set end of noteList to noteName & "|||" & noteModified
                end if
            end repeat
            return noteList as string
        end tell
        '''

    success, output = await _run_applescript(script)

    if not success:
        return {"success": False, "error": output}

    notes = []
    if output:
        for line in output.split(", "):
            parts = line.split("|||")
            if parts[0]:
                note = {"name": parts[0].strip()}
                if len(parts) > 1:
                    note["modified"] = parts[1].strip()
                if len(parts) > 2:
                    note["folder"] = parts[2].strip()
                notes.append(note)

    return {
        "success": True,
        "data": {
            "notes": notes,
            "count": len(notes)
        }
    }


async def notes_search_handler(params: dict) -> dict:
    """搜索备忘录"""
    query = params.get("query", "")

    if not query:
        return {"success": False, "error": "缺少搜索关键词 (query)"}

    # AppleScript 搜索
    script = f'''
    tell application "Notes"
        set matchingNotes to {{}}
        repeat with eachNote in notes
            set noteName to name of eachNote
            set noteBody to body of eachNote
            if noteName contains "{query}" or noteBody contains "{query}" then
                set end of matchingNotes to noteName
            end if
        end repeat
        return matchingNotes as string
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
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


async def notes_create_handler(params: dict) -> dict:
    """创建新备忘录"""
    name = params.get("name")
    body = params.get("body", "")
    folder = params.get("folder")

    if not name:
        return {"success": False, "error": "缺少备忘录名称 (name)"}

    # 转义引号
    name = name.replace('"', '\\"')
    body = body.replace('"', '\\"').replace("\n", "\\n")

    if folder:
        folder = folder.replace('"', '\\"')
        script = f'''
        tell application "Notes"
            tell folder "{folder}"
                make new note with properties {{name:"{name}", body:"{body}"}}
            end tell
        end tell
        '''
    else:
        script = f'''
        tell application "Notes"
            make new note with properties {{name:"{name}", body:"{body}"}}
        end tell
        '''

    success, output = await _run_applescript(script)

    if not success:
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "name": name.replace('\\"', '"'),
            "created": True,
            "message": f"备忘录已创建: {name.replace('\\"', '"')}"
        }
    }


async def notes_read_handler(params: dict) -> dict:
    """读取备忘录内容"""
    name = params.get("name")

    if not name:
        return {"success": False, "error": "缺少备忘录名称 (name)"}

    name = name.replace('"', '\\"')

    script = f'''
    tell application "Notes"
        set targetNote to first note whose name is "{name}"
        set noteBody to body of targetNote
        set noteModified to modification date of targetNote as string
        set noteCreated to creation date of targetNote as string
        return noteBody & "|||" & noteModified & "|||" & noteCreated
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        if "can't get" in output.lower() or "not found" in output.lower():
            return {"success": False, "error": f"备忘录不存在: {name.replace('\\"', '"')}"}
        return {"success": False, "error": output}

    parts = output.split("|||")
    body = parts[0] if parts else ""
    modified = parts[1].strip() if len(parts) > 1 else ""
    created = parts[2].strip() if len(parts) > 2 else ""

    return {
        "success": True,
        "data": {
            "name": name.replace('\\"', '"'),
            "body": body,
            "modified": modified,
            "created": created
        }
    }


async def notes_delete_handler(params: dict) -> dict:
    """删除备忘录"""
    name = params.get("name")

    if not name:
        return {"success": False, "error": "缺少备忘录名称 (name)"}

    name = name.replace('"', '\\"')

    script = f'''
    tell application "Notes"
        set targetNote to first note whose name is "{name}"
        delete targetNote
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        if "can't get" in output.lower():
            return {"success": False, "error": f"备忘录不存在: {name.replace('\\"', '"')}"}
        return {"success": False, "error": output}

    return {
        "success": True,
        "data": {
            "name": name.replace('\\"', '"'),
            "deleted": True,
            "message": f"备忘录已删除: {name.replace('\\"', '"')}"
        }
    }


async def notes_folders_handler(params: dict) -> dict:
    """列出所有文件夹"""
    script = '''
    tell application "Notes"
        set folderList to {}
        repeat with eachFolder in folders
            set end of folderList to name of eachFolder
        end repeat
        return folderList as string
    end tell
    '''

    success, output = await _run_applescript(script)

    if not success:
        return {"success": False, "error": output}

    folders = []
    if output:
        for name in output.split(", "):
            if name.strip():
                folders.append({"name": name.strip()})

    return {
        "success": True,
        "data": {
            "folders": folders,
            "count": len(folders)
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "notes_list": notes_list_handler,
    "notes_search": notes_search_handler,
    "notes_create": notes_create_handler,
    "notes_read": notes_read_handler,
    "notes_delete": notes_delete_handler,
    "notes_folders": notes_folders_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "notes_list",
        "description": "列出所有备忘录。",
        "parameters": {
            "properties": {
                "folder": {"type": "string", "description": "限定特定文件夹（可选）"}
            },
            "required": []
        }
    },
    {
        "name": "notes_search",
        "description": "搜索备忘录内容。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "notes_create",
        "description": "创建新备忘录。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "备忘录名称"},
                "body": {"type": "string", "description": "备忘录内容（可选）"},
                "folder": {"type": "string", "description": "目标文件夹（可选）"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "notes_read",
        "description": "读取备忘录内容。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "备忘录名称"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "notes_delete",
        "description": "删除备忘录。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "备忘录名称"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "notes_folders",
        "description": "列出所有文件夹。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
