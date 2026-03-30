#!/usr/bin/env python3
"""
test_hooks_step67.py - Step 67 Hook 功能测试
测试新创建的内置Hook包功能
"""

import asyncio
import json
import logging
import sys
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


async def test_boot_hook():
    """测试 Boot Hook 功能"""
    logger.info("🔍 测试 Boot Hook...")
    
    try:
        from hooks.bundled.boot_hook import run_boot_check, print_boot_diagnosis
        
        # 运行启动检查
        report = await run_boot_check()
        
        logger.info(f"✅ Boot Hook 检查完成:")
        logger.info(f"   状态: {report['summary']['overall_status']}")
        logger.info(f"   通过: {report['summary']['passed_checks']}/{report['summary']['total_checks']}")
        
        # 打印详细诊断信息
        await print_boot_diagnosis()
        
        return True
    except Exception as e:
        logger.error(f"❌ Boot Hook 测试失败: {e}")
        return False


async def test_bootstrap_hook():
    """测试 Bootstrap Files Hook 功能"""
    logger.info("🔍 测试 Bootstrap Files Hook...")
    
    try:
        from hooks.bundled.bootstrap_files_hook import (
            inject_bootstrap_context,
            get_available_bootstrap_files,
            validate_bootstrap_setup
        )
        
        # 测试文件发现功能
        available_files = get_available_bootstrap_files(["."])
        logger.info(f"✅ 发现上下文文件: {len(available_files)} 个")
        for file_info in available_files:
            logger.info(f"   - {file_info['name']} ({file_info['size_bytes']} bytes)")
        
        # 测试配置验证
        validation_result = await validate_bootstrap_setup()
        logger.info(f"✅ 配置验证完成:")
        logger.info(f"   有效搜索路径: {len(validation_result['valid_search_paths'])}")
        logger.info(f"   可用文件总数: {validation_result['total_available_files']}")
        
        # 测试上下文注入（使用简单的基础提示词）
        base_prompt = "你是一个智能助手。"
        enhanced_prompt = await inject_bootstrap_context(
            base_prompt,
            search_paths=["."],
            exclude_files=[]
        )
        
        if len(enhanced_prompt) > len(base_prompt):
            logger.info("✅ 上下文注入成功")
            logger.info(f"   原始长度: {len(base_prompt)} 字符")
            logger.info(f"   增强长度: {len(enhanced_prompt)} 字符")
        else:
            logger.info("⚠️  上下文注入无内容（可能没有找到文件）")
        
        return True
    except Exception as e:
        logger.error(f"❌ Bootstrap Files Hook 测试失败: {e}")
        return False


async def test_session_memory_hook():
    """测试 Session Memory Hook 功能"""
    logger.info("🔍 测试 Session Memory Hook...")
    
    try:
        from hooks.bundled.session_memory_hook import (
            session_created_handler,
            agent_finished_handler,
            session_ended_handler,
            get_session_summary,
            list_all_sessions
        )
        from core.hooks import HookContext, HookEvent
        
        # 创建测试会话ID
        test_session_id = "test_session_123"
        
        # 测试会话创建处理器
        ctx_created = HookContext(
            event=HookEvent.SESSION_CREATED,
            session_id=test_session_id
        )
        await session_created_handler(ctx_created)
        logger.info("✅ 会话创建处理器执行成功")
        
        # 测试Agent完成处理器
        ctx_finished = HookContext(
            event=HookEvent.AGENT_FINISHED,
            session_id=test_session_id,
            turn_index=1,
            message_content="这是一个测试消息"
        )
        await agent_finished_handler(ctx_finished)
        logger.info("✅ Agent完成处理器执行成功")
        
        # 测试会话结束处理器
        ctx_ended = HookContext(
            event=HookEvent.SESSION_ENDED,
            session_id=test_session_id
        )
        await session_ended_handler(ctx_ended)
        logger.info("✅ 会话结束处理器执行成功")
        
        # 查询会话摘要
        summary = get_session_summary(test_session_id)
        if summary:
            logger.info(f"✅ 会话摘要生成成功: {summary[:100]}...")
        else:
            logger.info("⚠️  会话摘要为空")
        
        # 列出所有会话
        all_sessions = list_all_sessions()
        logger.info(f"✅ 会话列表查询成功: {len(all_sessions)} 个会话")
        
        return True
    except Exception as e:
        logger.error(f"❌ Session Memory Hook 测试失败: {e}")
        return False


async def test_hook_loader():
    """测试 Hook Loader 功能"""
    logger.info("🔍 测试 Hook Loader...")
    
    try:
        from hooks.hook_loader import load_bundled_hooks, run_startup_diagnostics
        
        # 加载所有Hook
        with open("config.json", "r") as f:
            config = json.load(f)
        
        load_results = await load_bundled_hooks(config)
        logger.info(f"✅ Hook加载完成: {load_results['summary']['status']}")
        logger.info(f"   启用: {load_results['summary']['enabled']}")
        logger.info(f"   成功: {load_results['summary']['loaded']}")
        logger.info(f"   失败: {load_results['summary']['errors']}")
        
        # 运行启动诊断
        diagnostics = await run_startup_diagnostics()
        logger.info("✅ 启动诊断完成")
        if "boot_check" in diagnostics and diagnostics["boot_check"]:
            boot_status = diagnostics["boot_check"].get("summary", {}).get("overall_status", "unknown")
            logger.info(f"   启动检查状态: {boot_status}")
        
        return True
    except Exception as e:
        logger.error(f"❌ Hook Loader 测试失败: {e}")
        return False


async def main():
    """主测试函数"""
    logger.info("🚀 开始 Step 67 Hook 功能测试")
    logger.info("=" * 50)
    
    test_results = []
    
    # 依次运行各项测试
    tests = [
        ("Boot Hook", test_boot_hook),
        ("Bootstrap Files Hook", test_bootstrap_hook),
        ("Session Memory Hook", test_session_memory_hook),
        ("Hook Loader", test_hook_loader),
    ]
    
    for test_name, test_func in tests:
        logger.info(f"\n📋 执行测试: {test_name}")
        logger.info("-" * 30)
        
        try:
            result = await test_func()
            test_results.append((test_name, result))
        except Exception as e:
            logger.error(f"❌ 测试 {test_name} 执行异常: {e}")
            test_results.append((test_name, False))
    
    # 输出测试总结
    logger.info("\n" + "=" * 50)
    logger.info("📊 测试总结")
    logger.info("=" * 50)
    
    passed = sum(1 for _, result in test_results if result)
    total = len(test_results)
    
    for test_name, result in test_results:
        status = "✅ 通过" if result else "❌ 失败"
        logger.info(f"{status} {test_name}")
    
    logger.info(f"\n总计: {passed}/{total} 项测试通过")
    
    if passed == total:
        logger.info("🎉 所有测试通过！Step 67 Hook 功能正常工作。")
        return 0
    else:
        logger.error("💥 部分测试失败，请检查相关实现。")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)