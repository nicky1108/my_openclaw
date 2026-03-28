#!/usr/bin/env python3
"""
测试 Upgrade 03 Session 持久化功能
"""

import asyncio
import os
from pathlib import Path

# 加载环境变量
from dotenv import load_dotenv
load_dotenv()

# 导入必要的模块
from core.tool_registry import ToolRegistry
from core.llm_client import LLMClient
from core.tool_parser import ToolParser
from core.prompt_builder import PromptBuilder
from core.session_manager import SessionManager
from agent import Agent

# 导入工具
from tools.echo import echo_handler
from tools.file_reader import read_file_handler
from tools.file_writer import write_file_handler
from tools.shell_runner import run_shell_handler
from tools.memory import memory_write_handler, memory_search_handler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def build_registry() -> ToolRegistry:
    """创建并注册所有工具"""
    registry = ToolRegistry()
    
    registry.register(
        "echo", echo_handler, base_dir="",
        description="将输入原样返回，用于测试",
        parameters=[{"name": "message", "type": "string", "description": "要回显的文字", "required": True}],
    )
    
    registry.register(
        "read_file", read_file_handler, base_dir=BASE_DIR,
        description="读取项目内的文件内容",
        parameters=[{"name": "path", "type": "string", "description": "文件路径", "required": True}],
    )
    
    registry.register(
        "write_file", write_file_handler, base_dir=BASE_DIR,
        description="向文件写入内容（覆盖写）",
        parameters=[
            {"name": "path", "type": "string", "description": "文件路径", "required": True},
            {"name": "content", "type": "string", "description": "要写入的内容", "required": True},
        ],
    )
    
    registry.register(
        "run_shell", run_shell_handler, base_dir=BASE_DIR,
        description="执行 shell 命令（仅限白名单命令）",
        parameters=[
            {"name": "command", "type": "string", "description": "命令字符串", "required": True},
            {"name": "cwd", "type": "string", "description": "工作目录（可选）", "required": False},
        ],
    )
    
    registry.register(
        "memory_write", memory_write_handler, base_dir="",
        description="把重要信息写入长期记忆，下次对话时还能找到。",
        parameters=[
            {"name": "content", "type": "string", "description": "要记录的内容", "required": True},
            {"name": "category", "type": "string", "description": "分类：user_preference / project_info / decision / general", "required": False},
        ],
    )
    
    registry.register(
        "memory_search", memory_search_handler, base_dir="",
        description="在长期记忆中搜索相关信息，用关键词匹配。",
        parameters=[
            {"name": "query", "type": "string", "description": "搜索关键词", "required": True},
            {"name": "limit", "type": "integer", "description": "最多返回几条，默认 5", "required": False},
        ],
    )
    
    return registry


def build_base_system_prompt() -> str:
    """返回基础 System Prompt 模板"""
    return """你是一个智能助手，可以使用工具帮助用户完成任务。

注意：只在需要使用工具时才调用，不要重复调用相同的工具和参数。
如果不需要调用工具，直接回答用户的问题即可。"""


async def test_session_persistence():
    """测试 Session 持久化功能"""
    print("=== Upgrade 03 Session 持久化测试 ===\n")
    
    # 初始化各模块
    registry = build_registry()
    base_system_prompt = build_base_system_prompt()
    llm_client = LLMClient()
    tool_parser = ToolParser()
    prompt_builder = PromptBuilder()
    
    agent = Agent(
        registry=registry,
        llm_client=llm_client,
        tool_parser=tool_parser,
        prompt_builder=prompt_builder,
    )
    
    # 创建 SessionManager
    session_manager = SessionManager(base_system_prompt=base_system_prompt, session_ttl=3600)
    
    # 测试 1：创建新 Session 并写盘
    print("测试 1：创建新 Session 并写盘")
    session = await session_manager.create_session("test_persistence")
    session.add_user_message("你好，我叫 allen")
    await session_manager.flush_session(session)
    
    # 检查磁盘文件是否存在
    session_file = Path(".openclaw-sessions/test_persistence.json")
    assert session_file.exists(), "Session 文件未创建"
    print(f"✓ Session 文件已创建: {session_file}")
    
    # 测试 2：模拟服务重启，恢复 Session
    print("\n测试 2：模拟服务重启，恢复 Session")
    # 清空当前 session_manager 的内存状态
    session_manager._sessions.clear()
    # 重新初始化（从磁盘恢复）
    await session_manager.initialize()
    
    restored_session = session_manager.get_session("test_persistence")
    assert restored_session is not None, "Session 未正确恢复"
    assert len(restored_session.messages) == 2, f"消息数量不正确: {len(restored_session.messages)}"
    assert restored_session.messages[1]["content"] == "你好，我叫 allen", "消息内容不正确"
    print("✓ Session 成功恢复")
    print(f"  消息历史: {len(restored_session.messages)} 条")
    print(f"  最后一条: {restored_session.messages[-1]['content']}")
    
    # 测试 3：继续对话
    print("\n测试 3：继续对话")
    # 使用恢复的 session
    restored_session.add_user_message("你还记得我的名字吗？")
    await session_manager.flush_session(restored_session)
    
    # 调用 Agent 处理
    messages = restored_session.get_messages()
    
    async def on_assistant_message(msg):
        if isinstance(msg, dict) and msg.get("content"):
            restored_session.add_assistant_message(msg)
        if isinstance(msg, dict) and msg.get("tool_calls"):
            restored_session.messages.append(msg)
        await session_manager.flush_session(restored_session)
    
    async def on_tool_result(msg):
        if isinstance(msg, dict) and msg.get("content"):
            restored_session.add_tool_result(
                tool_call_id=msg.get("tool_call_id", ""),
                content=msg.get("content", ""),
            )
        await session_manager.flush_session(restored_session)
    
    response = await agent.run(
        messages=messages,
        on_assistant_message=on_assistant_message,
        on_tool_result=on_tool_result,
    )
    
    print(f"Agent 回复: {response}")
    
    # 验证最终状态
    final_session = session_manager.get_session("test_persistence")
    print(f"最终消息数: {len(final_session.messages)}")
    for i, msg in enumerate(final_session.messages):
        content_preview = msg.get('content', '')[:50] if msg.get('content') else 'None'
        print(f"  {i+1}. {msg['role']}: {content_preview}...")
    
    # 检查是否有足够的消息（至少原始2条 + 新增2条）
    assert len(final_session.messages) >= 4, f"对话历史未正确保存，只有 {len(final_session.messages)} 条消息"
    print("✓ 对话历史正确保存")
    
    # 清理测试文件
    if session_file.exists():
        session_file.unlink()
        print("\n✓ 测试文件已清理")
    
    print("\n=== 所有测试通过！===")


if __name__ == "__main__":
    asyncio.run(test_session_persistence())