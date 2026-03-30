"""
skills/session-logs/tools.py — 历史对话日志搜索工具

搜索和查看保存在本地的历史会话记录。
"""

import json
import logging
import os
import glob
from datetime import datetime
from typing import Optional, List

logger = logging.getLogger(__name__)

# 会话数据目录
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data")


def _get_sessions_dir() -> str:
    """获取会话目录"""
    sessions_dir = os.path.join(DATA_DIR, "sessions")
    if not os.path.exists(sessions_dir):
        # 尝试其他可能的位置
        alt_dir = os.path.join(DATA_DIR, "session")
        if os.path.exists(alt_dir):
            return alt_dir
    return sessions_dir


def _list_session_files() -> List[str]:
    """列出所有会话文件"""
    sessions_dir = _get_sessions_dir()
    if not os.path.exists(sessions_dir):
        return []
    
    # 支持 .json 和 .jsonl 格式
    files = glob.glob(os.path.join(sessions_dir, "*.json"))
    files.extend(glob.glob(os.path.join(sessions_dir, "*.jsonl")))
    return sorted(files, key=os.path.getmtime, reverse=True)


def _read_session_file(filepath: str) -> dict:
    """读取会话文件"""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            if filepath.endswith(".jsonl"):
                # JSONL 格式，每行一个消息
                messages = []
                for line in f:
                    line = line.strip()
                    if line:
                        messages.append(json.loads(line))
                return {"messages": messages, "file": filepath}
            else:
                return json.load(f)
    except Exception as e:
        return {"error": str(e), "file": filepath}


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def search_sessions_handler(params: dict) -> dict:
    """搜索历史会话"""
    query = params.get("query", "").lower()
    limit = params.get("limit", 10)
    start_date = params.get("start_date")  # YYYY-MM-DD
    end_date = params.get("end_date")      # YYYY-MM-DD
    
    files = _list_session_files()
    results = []
    
    for filepath in files[:100]:  # 最多搜索 100 个文件
        if len(results) >= limit:
            break
        
        data = _read_session_file(filepath)
        if "error" in data:
            continue
        
        # 获取消息列表
        messages = data.get("messages") or data.get("message_history") or []
        
        # 搜索内容
        matched = False
        matched_content = []
        
        for msg in messages:
            content = msg.get("content", "") or msg.get("text", "")
            if isinstance(content, str) and query in content.lower():
                matched = True
                matched_content.append({
                    "role": msg.get("role", "unknown"),
                    "content": content[:200] + "..." if len(content) > 200 else content
                })
        
        if matched:
            # 获取文件修改时间
            mtime = os.path.getmtime(filepath)
            mtime_str = datetime.fromtimestamp(mtime).isoformat()
            
            session_id = os.path.basename(filepath).replace(".json", "").replace(".jsonl", "")
            
            results.append({
                "session_id": session_id,
                "modified": mtime_str,
                "matched_count": len(matched_content),
                "matches": matched_content[:3]  # 最多显示 3 个匹配
            })
    
    return {
        "success": True,
        "data": {
            "query": query,
            "total": len(results),
            "results": results[:limit]
        }
    }


async def get_session_handler(params: dict) -> dict:
    """获取特定会话内容"""
    session_id = params.get("session_id", "")
    include_messages = params.get("include_messages", True)
    
    if not session_id:
        return {"success": False, "error": "缺少 session_id 参数"}
    
    sessions_dir = _get_sessions_dir()
    
    # 尝试不同的文件格式
    possible_files = [
        os.path.join(sessions_dir, f"{session_id}.json"),
        os.path.join(sessions_dir, f"{session_id}.jsonl"),
    ]
    
    filepath = None
    for f in possible_files:
        if os.path.exists(f):
            filepath = f
            break
    
    if not filepath:
        return {"success": False, "error": f"会话 {session_id} 不存在"}
    
    data = _read_session_file(filepath)
    if "error" in data:
        return {"success": False, "error": data["error"]}
    
    messages = data.get("messages") or data.get("message_history") or []
    
    result = {
        "session_id": session_id,
        "file": filepath,
        "message_count": len(messages),
        "modified": datetime.fromtimestamp(os.path.getmtime(filepath)).isoformat()
    }
    
    if include_messages:
        result["messages"] = messages
    
    return {"success": True, "data": result}


async def list_recent_sessions_handler(params: dict) -> dict:
    """列出最近的会话"""
    limit = params.get("limit", 20)
    
    files = _list_session_files()
    sessions = []
    
    for filepath in files[:limit]:
        data = _read_session_file(filepath)
        
        messages = data.get("messages") or data.get("message_history") or []
        session_id = os.path.basename(filepath).replace(".json", "").replace(".jsonl", "")
        
        # 获取第一条用户消息作为标题
        title = "无标题"
        for msg in messages:
            if msg.get("role") == "user":
                content = msg.get("content", "") or msg.get("text", "")
                if content:
                    title = content[:50] + "..." if len(content) > 50 else content
                    break
        
        sessions.append({
            "session_id": session_id,
            "title": title,
            "message_count": len(messages),
            "modified": datetime.fromtimestamp(os.path.getmtime(filepath)).isoformat()
        })
    
    return {
        "success": True,
        "data": {
            "total": len(sessions),
            "sessions_dir": _get_sessions_dir(),
            "sessions": sessions
        }
    }


async def get_session_stats_handler(params: dict) -> dict:
    """获取会话统计"""
    files = _list_session_files()
    
    total_messages = 0
    total_user = 0
    total_assistant = 0
    
    for filepath in files[:50]:  # 统计最近 50 个会话
        data = _read_session_file(filepath)
        messages = data.get("messages") or data.get("message_history") or []
        
        total_messages += len(messages)
        for msg in messages:
            role = msg.get("role", "")
            if role == "user":
                total_user += 1
            elif role == "assistant":
                total_assistant += 1
    
    return {
        "success": True,
        "data": {
            "total_sessions": len(files),
            "total_messages": total_messages,
            "user_messages": total_user,
            "assistant_messages": total_assistant,
            "sessions_dir": _get_sessions_dir()
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "search_sessions": search_sessions_handler,
    "get_session": get_session_handler,
    "list_recent_sessions": list_recent_sessions_handler,
    "get_session_stats": get_session_stats_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "search_sessions",
        "description": "搜索历史会话内容，按关键词匹配。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "limit": {"type": "integer", "description": "返回数量（默认 10）"},
                "start_date": {"type": "string", "description": "开始日期 YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "结束日期 YYYY-MM-DD"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "get_session",
        "description": "获取特定会话的完整内容。",
        "parameters": {
            "properties": {
                "session_id": {"type": "string", "description": "会话 ID"},
                "include_messages": {"type": "boolean", "description": "是否包含消息内容（默认 true）"}
            },
            "required": ["session_id"]
        }
    },
    {
        "name": "list_recent_sessions",
        "description": "列出最近的会话列表。",
        "parameters": {
            "properties": {
                "limit": {"type": "integer", "description": "返回数量（默认 20）"}
            },
            "required": []
        }
    },
    {
        "name": "get_session_stats",
        "description": "获取会话统计数据。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
