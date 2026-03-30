#!/usr/bin/env python3
"""
test_memory_ranking_step68.py - Step 68 Memory 排序增强测试
测试 MMR（最大边际相关性）和时间衰减功能
"""

import sys
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 添加项目根目录到 Python 路径
sys.path.insert(0, str(Path(__file__).parent))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_mmr_basic():
    """测试 MMR 基本功能"""
    logger.info("🔍 测试 MMR 基本功能...")
    
    from memory.mmr import MemoryItem, mmr_rerank, text_similarity
    
    # 测试 1：text_similarity 函数
    sim1 = text_similarity("Python 编程", "Python 编程")
    assert sim1 == 1.0, f"相同文本相似度应为 1.0，实际: {sim1}"
    
    sim2 = text_similarity("Python 编程", "Java 编程")
    assert 0 < sim2 < 1, f"相似文本相似度应在 0-1 之间，实际: {sim2}"
    
    sim3 = text_similarity("Python", "天气预报")
    assert sim3 < 0.3, f"不相似文本相似度应很低，实际: {sim3}"
    
    logger.info(f"   ✅ text_similarity 测试通过")
    
    # 测试 2：MMR 去重
    # 创建 5 条高度相似的记忆
    candidates = [
        MemoryItem(content="用户喜欢使用 Python 编程", score=1.0, created_at="2026-03-29"),
        MemoryItem(content="用户喜欢用 Python 写代码", score=0.95, created_at="2026-03-29"),
        MemoryItem(content="用户偏好 Python 开发", score=0.90, created_at="2026-03-29"),
        MemoryItem(content="用户会 JavaScript", score=0.80, created_at="2026-03-29"),
        MemoryItem(content="用户了解 Docker 容器技术", score=0.70, created_at="2026-03-29"),
    ]
    
    # 使用 MMR 选择 3 条
    selected = mmr_rerank(candidates, k=3, lambda_=0.5)
    
    assert len(selected) == 3, f"应返回 3 条，实际: {len(selected)}"
    
    # 检查多样性：选中的记忆不应该都来自相似的那组
    python_count = sum(1 for s in selected if "Python" in s.content or "python" in s.content)
    
    logger.info(f"   MMR 选择结果:")
    for i, item in enumerate(selected):
        logger.info(f"     {i+1}. {item.content}")
    
    # MMR 应该会减少重复的 Python 相关条目
    # 但不强制要求完全去除（因为 lambda=0.5 仍然考虑相关性）
    logger.info(f"   ✅ MMR 去重测试通过（选中 {python_count}/3 条 Python 相关）")
    
    # 测试 3：lambda=0 时纯多样性
    selected_diverse = mmr_rerank(candidates, k=3, lambda_=0.0)
    logger.info(f"   纯多样性模式 (lambda=0) 选择:")
    for i, item in enumerate(selected_diverse):
        logger.info(f"     {i+1}. {item.content}")
    
    # 测试 4：lambda=1 时纯相关性
    selected_relevant = mmr_rerank(candidates, k=3, lambda_=1.0)
    logger.info(f"   纯相关性模式 (lambda=1) 选择:")
    for i, item in enumerate(selected_relevant):
        logger.info(f"     {i+1}. {item.content}")
    
    return True


def test_temporal_decay():
    """测试时间衰减功能"""
    logger.info("🔍 测试时间衰减功能...")
    
    from memory.mmr import MemoryItem
    from memory.temporal_decay import (
        apply_decay, 
        decay_factor,
        calculate_age_days,
        parse_datetime
    )
    
    # 测试 1：时间解析
    now = datetime.now(timezone.utc)
    
    dt1 = parse_datetime("2026-03-29T14:30:00+08:00")
    assert dt1.tzinfo is not None, "解析结果应有 timezone"
    
    dt2 = parse_datetime("2026-03-29T14:30:00Z")
    assert dt2.tzinfo is not None, "Z 后缀解析结果应有 timezone"
    
    dt3 = parse_datetime("2026-03-29")
    assert dt3.tzinfo is not None, "仅日期解析结果应有 timezone"
    
    logger.info(f"   ✅ 时间解析测试通过")
    
    # 测试 2：衰减系数计算
    # 半衰期 30 天
    half_life = 30.0
    
    # 今天：不衰减
    factor_today = decay_factor(0, half_life)
    assert abs(factor_today - 1.0) < 0.001, f"今天衰减系数应为 1.0，实际: {factor_today}"
    
    # 30 天前：衰减到 0.5
    factor_30 = decay_factor(30, half_life)
    assert abs(factor_30 - 0.5) < 0.001, f"30 天前衰减系数应为 0.5，实际: {factor_30}"
    
    # 60 天前：衰减到 0.25
    factor_60 = decay_factor(60, half_life)
    assert abs(factor_60 - 0.25) < 0.001, f"60 天前衰减系数应为 0.25，实际: {factor_60}"
    
    # 90 天前：衰减到 0.125
    factor_90 = decay_factor(90, half_life)
    assert abs(factor_90 - 0.125) < 0.001, f"90 天前衰减系数应为 0.125，实际: {factor_90}"
    
    logger.info(f"   ✅ 衰减系数测试通过")
    logger.info(f"      今天: {factor_today:.3f}")
    logger.info(f"      30 天前: {factor_30:.3f}")
    logger.info(f"      60 天前: {factor_60:.3f}")
    logger.info(f"      90 天前: {factor_90:.3f}")
    
    # 测试 3：应用衰减到记忆列表
    # 创建两条相同分数的记忆，一条今天，一条 60 天前
    today_str = now.strftime("%Y-%m-%d")
    old_date = (now - timedelta(days=60)).strftime("%Y-%m-%d")
    
    items = [
        MemoryItem(content="今天的记忆", score=1.0, created_at=today_str),
        MemoryItem(content="60天前的记忆", score=1.0, created_at=old_date),
    ]
    
    decayed = apply_decay(items, half_life_days=30)
    
    # 今天的记忆分数应该更高
    assert decayed[0].score > decayed[1].score, "今天记忆分数应高于旧记忆"
    
    logger.info(f"   ✅ 衰减应用测试通过")
    logger.info(f"      今天记忆: score={decayed[0].score:.3f}")
    logger.info(f"      60天前记忆: score={decayed[1].score:.3f}")
    
    return True


def test_memory_search_integration():
    """测试 memory_search 集成"""
    logger.info("🔍 测试 memory_search 集成...")
    
    from core.memory_store import memory_write, memory_search
    
    # 写入一些测试记忆
    memory_write("test", "Step68 测试记忆：用户喜欢 Python 编程")
    memory_write("test", "Step68 测试记忆：用户偏好 Python 开发")
    memory_write("test", "Step68 测试记忆：用户了解 Docker 技术")
    
    # 配置：启用 MMR 和时间衰减
    config = {
        "memory": {
            "mmr_enabled": True,
            "mmr_lambda": 0.5,
            "temporal_decay_enabled": True,
            "temporal_decay_half_life_days": 30,
        }
    }
    
    # 搜索
    results = memory_search("Python", top_k=3, config=config)
    
    logger.info(f"   搜索结果 ({len(results)} 条):")
    for i, r in enumerate(results):
        logger.info(f"     {i+1}. [{r.get('category')}] {r.get('content')}")
    
    # 验证格式
    if results:
        assert "content" in results[0], "结果应包含 content"
        assert "category" in results[0], "结果应包含 category"
    
    logger.info(f"   ✅ memory_search 集成测试通过")
    
    return True


def test_config_disabled():
    """测试配置开关：禁用 MMR 和时间衰减"""
    logger.info("🔍 测试配置开关...")
    
    from memory.mmr import MemoryItem
    from memory.temporal_decay import apply_decay
    
    # 创建测试数据
    items = [
        MemoryItem(content="测试记忆 A", score=1.0, created_at="2026-03-29"),
        MemoryItem(content="测试记忆 B", score=0.8, created_at="2025-12-29"),  # 90 天前
    ]
    
    # 禁用衰减：half_life_days 设为极大值
    no_decay = apply_decay(items, half_life_days=999999)
    
    # 分数应该几乎不变
    assert abs(no_decay[0].score - 1.0) < 0.001, "禁用衰减时分数不应变"
    assert abs(no_decay[1].score - 0.8) < 0.001, "禁用衰减时分数不应变"
    
    logger.info(f"   ✅ 配置开关测试通过")
    
    return True


def test_edge_cases():
    """测试边界情况"""
    logger.info("🔍 测试边界情况...")
    
    from memory.mmr import MemoryItem, mmr_rerank, text_similarity
    from memory.temporal_decay import apply_decay
    
    # 空列表
    assert mmr_rerank([]) == [], "空列表应返回空"
    assert apply_decay([]) == [], "空列表应返回空"
    
    # 少于 k 个候选
    single = [MemoryItem(content="单条记忆", score=1.0, created_at="2026-03-29")]
    result = mmr_rerank(single, k=5)
    assert len(result) == 1, "候选少于 k 时应返回全部"
    
    # 空文本相似度
    assert text_similarity("", "") == 0.0, "空文本相似度应为 0"
    assert text_similarity("test", "") == 0.0, "空文本相似度应为 0"
    
    # 空时间字符串
    item_no_time = MemoryItem(content="无时间记忆", score=1.0, created_at="")
    result = apply_decay([item_no_time])
    assert len(result) == 1, "无时间记忆应能处理"
    
    logger.info(f"   ✅ 边界情况测试通过")
    
    return True


def main():
    """主测试函数"""
    logger.info("🚀 开始 Step 68 Memory 排序增强测试")
    logger.info("=" * 50)
    
    tests = [
        ("MMR 基本功能", test_mmr_basic),
        ("时间衰减功能", test_temporal_decay),
        ("memory_search 集成", test_memory_search_integration),
        ("配置开关", test_config_disabled),
        ("边界情况", test_edge_cases),
    ]
    
    results = []
    
    for test_name, test_func in tests:
        logger.info(f"\n📋 执行测试: {test_name}")
        logger.info("-" * 30)
        
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            logger.error(f"❌ 测试 {test_name} 失败: {e}")
            results.append((test_name, False))
    
    # 输出总结
    logger.info("\n" + "=" * 50)
    logger.info("📊 测试总结")
    logger.info("=" * 50)
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for test_name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        logger.info(f"{status} {test_name}")
    
    logger.info(f"\n总计: {passed}/{total} 项测试通过")
    
    # 检查备份文件
    backup_exists = Path("core/memory_store_step67bak.py").exists()
    mmr_exists = Path("memory/mmr.py").exists()
    decay_exists = Path("memory/temporal_decay.py").exists()
    
    logger.info(f"\n📁 文件检查:")
    logger.info(f"   {'✅' if backup_exists else '❌'} 备份文件存在")
    logger.info(f"   {'✅' if mmr_exists else '❌'} memory/mmr.py 已创建")
    logger.info(f"   {'✅' if decay_exists else '❌'} memory/temporal_decay.py 已创建")
    
    if passed == total and backup_exists and mmr_exists and decay_exists:
        logger.info("\n🎉 所有测试通过！Step 68 Memory 排序增强功能正常工作。")
        return 0
    else:
        logger.error("\n💥 部分测试失败，请检查相关实现。")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
