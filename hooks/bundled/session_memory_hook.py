"""
hooks/bundled/session_memory_hook.py — 会话记忆管理 Hook
Step 67 新增：会话开始加载历史记忆，结束时生成摘要

功能：
  1. 会话开始时加载相关历史记忆
  2. 会话进行中维护上下文记忆
  3. 会话结束时生成智能摘要
  4. 支持记忆持久化和检索

集成点：
  - SESSION_CREATED 事件：加载历史记忆
  - AGENT_FINISHED 事件：更新记忆
  - SESSION_ENDED 事件：生成摘要和保存记忆

使用方式：
    # 在 server.py 中注册 hook
    from hooks.bundled.session_memory_hook import (
        session_created_handler,
        agent_finished_handler, 
        session_ended_handler
    )
    
    hook_registry.register(HookEvent.SESSION_CREATED, session_created_handler)
    hook_registry.register(HookEvent.AGENT_FINISHED, agent_finished_handler)
    hook_registry.register(HookEvent.SESSION_ENDED, session_ended_handler)
"""

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set

from core.hooks import HookContext, HookEvent

# 模块级 logger
_logger = logging.getLogger(__name__)

# 记忆存储目录
_MEMORY_DIR = Path("data/memory_sessions")
_MEMORY_DIR.mkdir(parents=True, exist_ok=True)

# 会话记忆的最大历史轮次
MAX_HISTORY_TURNS = 10

# 摘要生成的最小交互轮次
MIN_TURNS_FOR_SUMMARY = 3


@dataclass
class SessionMemory:
    """会话记忆数据结构"""
    session_id: str
    created_at: str
    last_updated: str
    interaction_count: int
    message_history: List[Dict[str, any]]
    topics_discussed: List[str]
    key_entities: List[str]
    summary: Optional[str] = None
    tags: List[str] = None
    
    def __post_init__(self):
        if self.tags is None:
            self.tags = []


def _get_memory_file_path(session_id: str) -> Path:
    """获取会话记忆文件路径"""
    return _MEMORY_DIR / f"{session_id}.json"


def _save_session_memory(memory: SessionMemory) -> bool:
    """保存会话记忆到文件"""
    try:
        file_path = _get_memory_file_path(memory.session_id)
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(memory.__dict__, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        _logger.error(f"[session_memory_hook] 保存记忆失败 {memory.session_id}: {e}")
        return False


def _load_session_memory(session_id: str) -> Optional[SessionMemory]:
    """从文件加载会话记忆"""
    try:
        file_path = _get_memory_file_path(session_id)
        if not file_path.exists():
            return None
            
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return SessionMemory(**data)
    except Exception as e:
        _logger.error(f"[session_memory_hook] 加载记忆失败 {session_id}: {e}")
        return None


def _extract_topics_from_message(message: str) -> List[str]:
    """从消息中提取话题关键词（简化实现）"""
    # 这里可以集成更复杂的NLP处理
    topics = []
    
    # 简单的关键词匹配（实际应用中应该使用NLP模型）
    topic_keywords = {
        "技术": ["代码", "编程", "开发", "bug", "调试", "算法"],
        "项目": ["项目", "需求", "计划", "进度", "deadline"],
        "学习": ["学习", "教程", "文档", "理解", "概念"],
        "工具": ["工具", "软件", "框架", "库", "插件"]
    }
    
    message_lower = message.lower()
    for topic, keywords in topic_keywords.items():
        if any(keyword in message_lower for keyword in keywords):
            topics.append(topic)
    
    return topics[:3]  # 限制返回最多3个话题


def _extract_entities_from_message(message: str) -> List[str]:
    """从消息中提取实体（简化实现）"""
    # 这里可以集成NER（命名实体识别）模型
    entities = []
    
    # 简单的实体识别规则
    tech_entities = ["Python", "JavaScript", "React", "Vue", "Docker", "Kubernetes"]
    message_words = message.split()
    
    for entity in tech_entities:
        if entity in message_words:
            entities.append(entity)
    
    return entities[:5]  # 限制返回最多5个实体


async def session_created_handler(ctx: HookContext) -> None:
    """
    SESSION_CREATED 事件处理器：会话创建时加载历史记忆
    
    功能：
      1. 检查是否存在相关历史会话
      2. 加载最近的相关记忆
      3. 将记忆内容注入到会话上下文中
    """
    session_id = ctx.session_id
    _logger.info(f"[session_memory_hook] 会话创建: {session_id}")
    
    # 初始化新的会话记忆
    memory = SessionMemory(
        session_id=session_id,
        created_at=datetime.now().isoformat(),
        last_updated=datetime.now().isoformat(),
        interaction_count=0,
        message_history=[],
        topics_discussed=[],
        key_entities=[]
    )
    
    # 尝试加载历史记忆（这里可以实现相似会话检索）
    # 简化实现：暂不加载历史记忆
    # 实际应用中可以根据用户ID、话题等检索相关历史
    
    # 保存初始记忆状态
    if _save_session_memory(memory):
        _logger.debug(f"[session_memory_hook] 初始化记忆: {session_id}")
    else:
        _logger.warning(f"[session_memory_hook] 初始化记忆失败: {session_id}")


async def agent_finished_handler(ctx: HookContext) -> None:
    """
    AGENT_FINISHED 事件处理器：每轮对话结束后更新记忆
    
    功能：
      1. 记录本轮对话内容
      2. 提取话题和实体信息
      3. 更新记忆统计数据
      4. 维护消息历史（限制长度）
    """
    session_id = ctx.session_id
    turn_index = ctx.turn_index or 0
    
    _logger.debug(f"[session_memory_hook] 更新记忆: {session_id} (轮次: {turn_index})")
    
    # 加载现有记忆
    memory = _load_session_memory(session_id)
    if not memory:
        _logger.warning(f"[session_memory_hook] 未找到会话记忆: {session_id}")
        return
    
    # 更新时间戳
    memory.last_updated = datetime.now().isoformat()
    memory.interaction_count = turn_index + 1
    
    # 记录消息历史（如果提供了消息内容）
    if ctx.message_content:
        message_record = {
            "turn": turn_index,
            "timestamp": datetime.now().isoformat(),
            "content": ctx.message_content[:500],  # 限制长度
            "role": "user"  # 简化处理，实际应该是具体的角色
        }
        memory.message_history.append(message_record)
        
        # 提取话题和实体
        topics = _extract_topics_from_message(ctx.message_content)
        entities = _extract_entities_from_message(ctx.message_content)
        
        # 更新话题列表（去重）
        for topic in topics:
            if topic not in memory.topics_discussed:
                memory.topics_discussed.append(topic)
        
        # 更新实体列表（去重）
        for entity in entities:
            if entity not in memory.key_entities:
                memory.key_entities.append(entity)
        
        # 限制历史记录长度
        if len(memory.message_history) > MAX_HISTORY_TURNS:
            memory.message_history = memory.message_history[-MAX_HISTORY_TURNS:]
    
    # 保存更新后的记忆
    if _save_session_memory(memory):
        _logger.debug(f"[session_memory_hook] 记忆更新成功: {session_id}")
    else:
        _logger.error(f"[session_memory_hook] 记忆更新失败: {session_id}")


async def session_ended_handler(ctx: HookContext) -> None:
    """
    SESSION_ENDED 事件处理器：会话结束时生成摘要和清理
    
    功能：
      1. 生成会话智能摘要
      2. 标记重要话题和实体
      3. 保存最终记忆状态
      4. 可选：触发记忆归档或清理
    """
    session_id = ctx.session_id
    _logger.info(f"[session_memory_hook] 会话结束: {session_id}")
    
    # 加载会话记忆
    memory = _load_session_memory(session_id)
    if not memory:
        _logger.warning(f"[session_memory_hook] 会话结束时未找到记忆: {session_id}")
        return
    
    # 更新结束时间
    memory.last_updated = datetime.now().isoformat()
    
    # 生成摘要（如果交互轮次足够）
    if memory.interaction_count >= MIN_TURNS_FOR_SUMMARY and memory.message_history:
        try:
            summary = _generate_session_summary(memory)
            memory.summary = summary
            _logger.info(f"[session_memory_hook] 生成摘要成功: {session_id}")
        except Exception as e:
            _logger.error(f"[session_memory_hook] 生成摘要失败 {session_id}: {e}")
    
    # 保存最终记忆状态
    if _save_session_memory(memory):
        _logger.info(
            f"[session_memory_hook] 会话记忆保存完成: {session_id} "
            f"(交互轮次: {memory.interaction_count}, 话题: {len(memory.topics_discussed)})"
        )
    else:
        _logger.error(f"[session_memory_hook] 保存最终记忆失败: {session_id}")


def _generate_session_summary(memory: SessionMemory) -> str:
    """
    生成会话摘要（简化实现）
    
    参数：
        memory: 会话记忆对象
        
    返回：
        生成的摘要文本
    """
    # 简化的摘要生成逻辑
    summary_parts = []
    
    # 基本统计信息
    summary_parts.append(f"本次会话共进行了 {memory.interaction_count} 轮交互。")
    
    # 主要话题
    if memory.topics_discussed:
        topics_str = "、".join(memory.topics_discussed)
        summary_parts.append(f"主要讨论了以下话题：{topics_str}。")
    
    # 涉及的技术/实体
    if memory.key_entities:
        entities_str = "、".join(memory.key_entities)
        summary_parts.append(f"涉及的主要技术/工具：{entities_str}。")
    
    # 消息历史概览
    if memory.message_history:
        recent_messages = memory.message_history[-3:]  # 最近3条消息
        recent_content = "；".join([msg["content"] for msg in recent_messages])
        summary_parts.append(f"最近讨论内容：{recent_content}")
    
    return "".join(summary_parts)


def get_session_summary(session_id: str) -> Optional[str]:
    """
    获取指定会话的摘要
    
    参数：
        session_id: 会话ID
        
    返回：
        会话摘要文本，如果不存在则返回None
    """
    memory = _load_session_memory(session_id)
    return memory.summary if memory and memory.summary else None


def get_session_topics(session_id: str) -> List[str]:
    """
    获取指定会话讨论的话题
    
    参数：
        session_id: 会话ID
        
    返回：
        话题列表
    """
    memory = _load_session_memory(session_id)
    return memory.topics_discussed if memory else []


def get_session_entities(session_id: str) -> List[str]:
    """
    获取指定会话涉及的实体
    
    参数：
        session_id: 会话ID
        
    返回：
        实体列表
    """
    memory = _load_session_memory(session_id)
    return memory.key_entities if memory else []


def list_all_sessions() -> List[Dict[str, any]]:
    """
    列出所有已保存的会话记忆
    
    返回：
        会话信息列表
    """
    sessions = []
    
    try:
        for file_path in _MEMORY_DIR.glob("*.json"):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    sessions.append({
                        "session_id": data["session_id"],
                        "created_at": data["created_at"],
                        "last_updated": data["last_updated"],
                        "interaction_count": data["interaction_count"],
                        "has_summary": bool(data.get("summary")),
                        "topic_count": len(data.get("topics_discussed", []))
                    })
            except Exception as e:
                _logger.warning(f"[session_memory_hook] 读取会话文件失败 {file_path}: {e}")
                
    except Exception as e:
        _logger.error(f"[session_memory_hook] 列出会话失败: {e}")
    
    return sorted(sessions, key=lambda x: x["last_updated"], reverse=True)