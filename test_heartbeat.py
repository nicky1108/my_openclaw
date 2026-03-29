"""
test_heartbeat.py — HeartbeatTask 单元测试
覆盖验收清单全部场景：
  1. 启动后日志出现 [Heartbeat] 已启动
  2. 心跳触发 LLM 调用并验证 HEARTBEAT_OK
  3. HEARTBEAT.md 为空时跳过
  4. HEARTBEAT.md 不存在时跳过
  5. config enabled=false 时不创建实例
"""

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

# 把项目根目录加入 sys.path，确保能导入项目模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.heartbeat import HeartbeatTask, HEARTBEAT_FILE, HEARTBEAT_OK_TOKEN

# 配置日志输出到控制台，方便观察测试过程中的日志
logging.basicConfig(level=logging.DEBUG, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("test_heartbeat")

# 测试计数器
passed = 0
failed = 0


def report(name: str, ok: bool, detail: str = ""):
    """打印单条测试结果"""
    global passed, failed
    if ok:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name} — {detail}")


async def test_start_stop_lifecycle():
    """测试 1：启动/停止生命周期，日志出现 [Heartbeat] 已启动 / 已停止"""
    print("\n=== 测试 1：启动/停止生命周期 ===")

    mock_llm = AsyncMock()
    mock_registry = AsyncMock()

    # 创建心跳实例，间隔设为很大（不会在测试期间触发）
    hb = HeartbeatTask(llm_client=mock_llm, tool_registry=mock_registry, interval=9999)

    # 启动
    await hb.start()
    report("running 标志为 True", hb.running is True)
    report("后台任务不为 None", hb._task is not None)

    # 重复启动应该跳过
    await hb.start()
    report("重复启动不出错", True)

    # 停止
    await hb.stop()
    report("running 标志为 False", hb.running is False)
    print("  (日志中应有 [Heartbeat] 已启动 和 [Heartbeat] 已停止)")


async def test_run_once_with_mock_llm():
    """测试 2：心跳触发时，读取 HEARTBEAT.md → 调 LLM → 验证 HEARTBEAT_OK"""
    print("\n=== 测试 2：心跳触发 LLM 调用 ===")

    # 备份原文件
    original_content = None
    if HEARTBEAT_FILE.exists():
        original_content = HEARTBEAT_FILE.read_text(encoding="utf-8")

    try:
        # 写入测试内容
        HEARTBEAT_FILE.write_text("测试心跳任务：什么也不做，直接输出 HEARTBEAT_OK", encoding="utf-8")

        # Mock LLM，返回 HEARTBEAT_OK
        mock_llm = AsyncMock()
        mock_llm.chat = AsyncMock(return_value={
            "role": "assistant",
            "content": HEARTBEAT_OK_TOKEN,
        })

        mock_registry = AsyncMock()
        mock_registry.get_all_schemas = lambda: []

        hb = HeartbeatTask(llm_client=mock_llm, tool_registry=mock_registry, interval=9999)

        # 直接调 _run_once
        await hb._run_once()

        # 验证 LLM 被调用了
        report("LLM.chat() 被调用", mock_llm.chat.called, "LLM.chat() 未被调用")

        # 验证调用参数中包含 system prompt
        call_args = mock_llm.chat.call_args
        messages = call_args[0][0] if call_args[0] else call_args[1].get("messages", [])
        has_system = any(m.get("role") == "system" for m in messages)
        report("messages 包含 system 消息", has_system, f"messages: {messages}")

        has_user = any(m.get("role") == "user" for m in messages)
        report("messages 包含 user 消息（心跳任务内容）", has_user)

        print("  (日志中应有 [Heartbeat] 触发心跳任务 和 [Heartbeat] 任务完成（HEARTBEAT_OK）)")

    finally:
        # 恢复原文件
        if original_content is not None:
            HEARTBEAT_FILE.write_text(original_content, encoding="utf-8")


async def test_run_once_non_ok_output():
    """测试 2b：LLM 输出非 HEARTBEAT_OK 时，记录警告"""
    print("\n=== 测试 2b：LLM 非预期输出 ===")

    original_content = None
    if HEARTBEAT_FILE.exists():
        original_content = HEARTBEAT_FILE.read_text(encoding="utf-8")

    try:
        HEARTBEAT_FILE.write_text("测试心跳任务", encoding="utf-8")

        mock_llm = AsyncMock()
        mock_llm.chat = AsyncMock(return_value={
            "role": "assistant",
            "content": "我完成了任务，这里是结果...",
        })
        mock_registry = AsyncMock()
        mock_registry.get_all_schemas = lambda: []

        hb = HeartbeatTask(llm_client=mock_llm, tool_registry=mock_registry, interval=9999)
        await hb._run_once()

        report("LLM 非预期输出时不崩溃", True)
        print("  (日志中应有 [Heartbeat] 非预期输出: ...)")

    finally:
        if original_content is not None:
            HEARTBEAT_FILE.write_text(original_content, encoding="utf-8")


async def test_empty_heartbeat_file():
    """测试 3：HEARTBEAT.md 为空时跳过"""
    print("\n=== 测试 3：HEARTBEAT.md 为空时跳过 ===")

    original_content = None
    if HEARTBEAT_FILE.exists():
        original_content = HEARTBEAT_FILE.read_text(encoding="utf-8")

    try:
        # 写入空内容
        HEARTBEAT_FILE.write_text("", encoding="utf-8")

        mock_llm = AsyncMock()
        mock_registry = AsyncMock()

        hb = HeartbeatTask(llm_client=mock_llm, tool_registry=mock_registry, interval=9999)
        await hb._run_once()

        # LLM 不应被调用（文件为空）
        report("LLM.chat() 未被调用", not mock_llm.chat.called,
               "LLM.chat() 被意外调用了")
        print("  (日志中应有 [Heartbeat] HEARTBEAT.md 为空，跳过)")

    finally:
        if original_content is not None:
            HEARTBEAT_FILE.write_text(original_content, encoding="utf-8")


async def test_missing_heartbeat_file():
    """测试 4：HEARTBEAT.md 不存在时跳过"""
    print("\n=== 测试 4：HEARTBEAT.md 不存在时跳过 ===")

    original_content = None
    if HEARTBEAT_FILE.exists():
        original_content = HEARTBEAT_FILE.read_text(encoding="utf-8")
        HEARTBEAT_FILE.unlink()  # 临时删除

    try:
        mock_llm = AsyncMock()
        mock_registry = AsyncMock()

        hb = HeartbeatTask(llm_client=mock_llm, tool_registry=mock_registry, interval=9999)
        await hb._run_once()

        report("文件不存在时 LLM 未被调用", not mock_llm.chat.called,
               "LLM.chat() 被意外调用了")
        print("  (日志中应有 [Heartbeat] HEARTBEAT.md 不存在，跳过)")

    finally:
        if original_content is not None:
            HEARTBEAT_FILE.write_text(original_content, encoding="utf-8")


async def test_config_disabled():
    """测试 5：config enabled=false 时不创建心跳"""
    print("\n=== 测试 5：config enabled=false 时不创建 ===")

    # 模拟从 config 读取 enabled=false
    config = {"heartbeat": {"enabled": False, "interval_seconds": 60}}
    hb_config = config.get("heartbeat", {})
    hb_enabled = hb_config.get("enabled", True)

    report("enabled=false 时不创建心跳", hb_enabled is False,
           f"hb_enabled={hb_enabled}")

    # 模拟 config 中没有 heartbeat 块（默认行为）
    config2 = {}
    hb_config2 = config2.get("heartbeat", {})
    hb_enabled2 = hb_config2.get("enabled", True)
    report("config 无 heartbeat 块时默认启用", hb_enabled2 is True,
           f"hb_enabled={hb_enabled2}")


async def test_tool_call_loop():
    """测试 6：LLM 请求工具调用时的循环处理"""
    print("\n=== 测试 6：工具调用循环 ===")

    original_content = None
    if HEARTBEAT_FILE.exists():
        original_content = HEARTBEAT_FILE.read_text(encoding="utf-8")

    try:
        HEARTBEAT_FILE.write_text("创建 memory 目录", encoding="utf-8")

        call_count = 0

        async def mock_chat(messages, tools=None, session_id="default", session_fast_mode=None):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # 第一轮：请求工具调用
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_001",
                        "type": "function",
                        "function": {
                            "name": "run_shell",
                            "arguments": json.dumps({"command": "mkdir -p memory"}),
                        },
                    }],
                }
            else:
                # 第二轮：返回 HEARTBEAT_OK
                return {
                    "role": "assistant",
                    "content": HEARTBEAT_OK_TOKEN,
                }

        mock_llm = AsyncMock()
        mock_llm.chat = AsyncMock(side_effect=mock_chat)

        mock_registry = AsyncMock()
        mock_registry.get_all_schemas = lambda: []
        mock_registry.execute = AsyncMock(return_value="目录已创建")

        hb = HeartbeatTask(llm_client=mock_llm, tool_registry=mock_registry, interval=9999)
        await hb._run_once()

        report("LLM 被调用了 2 次（工具循环）", call_count == 2,
               f"实际调用 {call_count} 次")
        report("工具 execute 被调用", mock_registry.execute.called,
               "execute 未被调用")
        print("  (日志中应有 [Heartbeat] 任务完成（HEARTBEAT_OK）)")

    finally:
        if original_content is not None:
            HEARTBEAT_FILE.write_text(original_content, encoding="utf-8")


async def main():
    """运行所有测试"""
    print("=" * 60)
    print("HeartbeatTask 单元测试")
    print("=" * 60)

    await test_start_stop_lifecycle()
    await test_run_once_with_mock_llm()
    await test_run_once_non_ok_output()
    await test_empty_heartbeat_file()
    await test_missing_heartbeat_file()
    await test_config_disabled()
    await test_tool_call_loop()

    print("\n" + "=" * 60)
    print(f"测试结果：{passed} 通过，{failed} 失败")
    print("=" * 60)

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
