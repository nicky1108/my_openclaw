#!/usr/bin/env python3
"""
dedup 功能完整测试脚本
测试所有验收标准
"""

import asyncio
import time
from core.dedup import MessageDedup
from core.session_manager import SessionManager
from agent import Agent
from gateway.gateway import Gateway

async def test_dedup_comprehensive():
    print("=== 开始 dedup 功能全面测试 ===\n")
    
    # 1. 测试 core/dedup.py 基本功能
    print("1. 测试 core/dedup.py 基本功能...")
    dedup = MessageDedup(ttl_seconds=3)  # 3秒 TTL 便于测试
    
    # 测试相同 4 字段 key 发送两次
    result1 = dedup.is_duplicate("provider1", "account1", "peer1", "message1")
    print(f"   第一次消息: {result1} (期望: False)")
    assert result1 == False, "第一次消息应该是 False"
    
    result2 = dedup.is_duplicate("provider1", "account1", "peer1", "message1")
    print(f"   重复消息: {result2} (期望: True)")
    assert result2 == True, "重复消息应该是 True"
    
    # 测试不同 message_id
    result3 = dedup.is_duplicate("provider1", "account1", "peer1", "message2")
    print(f"   不同消息ID: {result3} (期望: False)")
    assert result3 == False, "不同消息ID应该是 False"
    
    # 测试 TTL 过期
    print("   等待 4 秒让消息过期...")
    time.sleep(4)
    result4 = dedup.is_duplicate("provider1", "account1", "peer1", "message1")
    print(f"   过期后重发: {result4} (期望: False)")
    assert result4 == False, "过期后应该可以重新处理"
    
    stats = dedup.stats()
    print(f"   统计信息: {stats}")
    assert "cached_keys" in stats and "ttl_seconds" in stats, "stats 应该包含必要字段"
    print("   ✓ core/dedup.py 基本功能测试通过\n")
    
    # 2. 测试 Gateway 集成
    print("2. 测试 Gateway 集成...")
    
    # 创建模拟依赖（简化版）
    class SimpleSessionManager(SessionManager):
        def __init__(self):
            pass
            
        async def get_or_create(self, session_id):
            class MockSession:
                agent_running = False
                def request_interrupt(self):
                    pass
            return MockSession()
            
        def inject_relevant_memory(self, session, message):
            pass  # 简化处理
            
        async def append_user_message(self, session_id, content, metadata=None):
            pass  # 简化处理
            
        async def save(self, session):
            pass  # 简化处理
    
    class SimpleAgent(Agent):
        def __init__(self):
            pass
            
        async def run(self, session_key, user_message, extra_system_prompt="", 
                     channel_id=None, adapter=None, on_assistant_message=None,
                     on_tool_call=None, on_tool_result=None, on_compaction=None):
            # 模拟 Agent 处理
            if on_assistant_message:
                await on_assistant_message("测试回复")
            return "测试回复"
    
    # 初始化 Gateway
    session_mgr = SimpleSessionManager()
    agent = SimpleAgent()
    gateway = Gateway(session_mgr, agent)
    
    print(f"   Gateway dedup TTL: {gateway.dedup.ttl} 秒")
    assert gateway.dedup.ttl == 1200, "默认 TTL 应该是 1200 秒"
    
    # 测试消息处理
    metadata = {
        "channel_id": "test_channel",
        "bot_id": "bot123", 
        "user_id": "user456",
        "message_id": "msg789"
    }
    
    # 记录处理次数
    process_count = 0
    
    # 模拟 _dispatch_to_agent 方法来统计调用次数
    original_dispatch = gateway._dispatch_to_agent
    async def counting_dispatch(session_id, content, metadata):
        nonlocal process_count
        process_count += 1
        print(f"   消息被处理第 {process_count} 次")
        # 调用原始方法
        if hasattr(gateway, '_original_dispatch'):
            await gateway._original_dispatch(session_id, content, metadata)
    
    gateway._original_dispatch = original_dispatch
    gateway._dispatch_to_agent = counting_dispatch
    
    # 发送第一次消息
    await gateway.handle_incoming_message("test_session", "第一次消息", metadata)
    assert process_count == 1, "第一次消息应该被处理"
    print(f"   第一次处理完成，处理次数: {process_count}")
    
    # 发送重复消息
    await gateway.handle_incoming_message("test_session", "重复消息", metadata)
    assert process_count == 1, "重复消息不应该增加处理次数"
    print(f"   重复消息处理完成，处理次数: {process_count} (期望: 1)")
    
    # 发送不同消息 ID
    metadata2 = metadata.copy()
    metadata2["message_id"] = "msg999"
    await gateway.handle_incoming_message("test_session", "不同消息", metadata2)
    assert process_count == 2, "不同消息应该增加处理次数"
    print(f"   不同消息处理完成，处理次数: {process_count} (期望: 2)")
    
    print("   ✓ Gateway 集成测试通过\n")
    
    # 3. 测试配置读取
    print("3. 测试配置读取...")
    config_stats = gateway.dedup.stats()
    print(f"   配置的 TTL: {config_stats['ttl_seconds']} 秒")
    assert config_stats["ttl_seconds"] == 1200, "配置 TTL 应该是 1200"
    print("   ✓ 配置读取测试通过\n")
    
    print("=== 所有测试通过！===")
    return True

if __name__ == "__main__":
    try:
        asyncio.run(test_dedup_comprehensive())
        print("\n🎉 dedup 功能验收测试全部通过！")
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        raise