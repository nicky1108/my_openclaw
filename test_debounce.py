"""
test_debounce.py — 防抖模块单元测试

验证 Upgrade 35 的防抖逻辑：
1. 同一 peer_id 在 300ms 内连发多条消息，应该合并
2. 不同 peer_id 的消息互不影响
3. window_ms=0 时立即触发（等效不防抖）
"""

import asyncio
import time
from core.debounce import DebounceManager, DebounceBuffer


class MockHandler:
    """模拟消息处理器，记录所有收到的消息"""

    def __init__(self):
        self.calls = []  # 记录所有调用

    async def __call__(self, message: dict):
        self.calls.append(message)


async def test_single_message():
    """测试：单条消息直接处理"""
    print("\n=== 测试 1：单条消息直接处理 ===")
    handler = MockHandler()
    debounce = DebounceManager(window_ms=100, handler=handler)

    # 推入一条消息
    await debounce.push({"peer_id": "user1", "text": "hello"})

    # 等待防抖窗口结束
    await asyncio.sleep(0.2)

    # 应该有 1 次调用
    assert len(handler.calls) == 1, f"期望 1 次调用，实际 {len(handler.calls)} 次"
    assert handler.calls[0]["text"] == "hello"
    print("✅ 单条消息直接处理 - 通过")


async def test_merge_messages():
    """测试：300ms 内连发 3 条消息，应该合并为 1 条"""
    print("\n=== 测试 2：连发消息合并 ===")
    handler = MockHandler()
    debounce = DebounceManager(window_ms=100, handler=handler)

    # 连发 3 条消息
    await debounce.push({"peer_id": "user1", "text": "消息1"})
    await asyncio.sleep(0.02)  # 稍微延迟
    await debounce.push({"peer_id": "user1", "text": "消息2"})
    await asyncio.sleep(0.02)
    await debounce.push({"peer_id": "user1", "text": "消息3"})

    # 等待防抖窗口结束
    await asyncio.sleep(0.2)

    # 应该只有 1 次调用，且文本是合并后的
    assert len(handler.calls) == 1, f"期望 1 次调用，实际 {len(handler.calls)} 次"
    merged_text = handler.calls[0]["text"]
    assert "消息1" in merged_text and "消息2" in merged_text and "消息3" in merged_text
    assert handler.calls[0].get("_debounced_count") == 3
    print(f"✅ 连发消息合并 - 通过，合并后: {merged_text}")


async def test_different_peers():
    """测试：不同 peer_id 的消息互不影响"""
    print("\n=== 测试 3：不同 peer_id 独立防抖 ===")
    handler = MockHandler()
    debounce = DebounceManager(window_ms=100, handler=handler)

    # 两个用户同时发消息
    await debounce.push({"peer_id": "user1", "text": "用户1的消息"})
    await debounce.push({"peer_id": "user2", "text": "用户2的消息"})

    # 等待防抖窗口结束
    await asyncio.sleep(0.2)

    # 应该有 2 次调用（每个 peer_id 各一次）
    assert len(handler.calls) == 2, f"期望 2 次调用，实际 {len(handler.calls)} 次"
    texts = [c["text"] for c in handler.calls]
    assert "用户1的消息" in texts and "用户2的消息" in texts
    print("✅ 不同 peer_id 独立防抖 - 通过")


async def test_zero_window():
    """测试：window_ms=0 时立即触发"""
    print("\n=== 测试 4：window_ms=0 立即触发 ===")
    handler = MockHandler()
    debounce = DebounceManager(window_ms=0, handler=handler)

    # 推入消息
    await debounce.push({"peer_id": "user1", "text": "test"})

    # 几乎不需要等待
    await asyncio.sleep(0.05)

    # 应该已经有 1 次调用
    assert len(handler.calls) == 1, f"期望 1 次调用，实际 {len(handler.calls)} 次"
    print("✅ window_ms=0 立即触发 - 通过")


async def test_sequential_messages():
    """测试：间隔超过窗口的消息不合并"""
    print("\n=== 测试 5：间隔超过窗口的消息分别处理 ===")
    handler = MockHandler()
    debounce = DebounceManager(window_ms=50, handler=handler)

    # 第一条消息
    await debounce.push({"peer_id": "user1", "text": "消息A"})
    await asyncio.sleep(0.1)  # 等待窗口结束

    # 第二条消息（窗口已过）
    await debounce.push({"peer_id": "user1", "text": "消息B"})
    await asyncio.sleep(0.1)  # 等待窗口结束

    # 应该有 2 次独立调用
    assert len(handler.calls) == 2, f"期望 2 次调用，实际 {len(handler.calls)} 次"
    assert handler.calls[0]["text"] == "消息A"
    assert handler.calls[1]["text"] == "消息B"
    print("✅ 间隔超过窗口的消息分别处理 - 通过")


async def main():
    """运行所有测试"""
    print("=" * 50)
    print("Upgrade 35 防抖模块单元测试")
    print("=" * 50)

    await test_single_message()
    await test_merge_messages()
    await test_different_peers()
    await test_zero_window()
    await test_sequential_messages()

    print("\n" + "=" * 50)
    print("🎉 所有测试通过！")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
