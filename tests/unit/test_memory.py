"""
L1 单元测试：记忆模块测试。
直接调用 memory/ 目录下的函数和类，不起服务。
对应测试手册模块07。
"""
import pytest
import os


@pytest.mark.mock
class TestMemoryFunctions:
    """记忆模块基础逻辑测试。"""

    def test_mmr_rerank_returns_list(self):
        """mmr_rerank 函数返回列表，且长度不超过 k。
        实际签名：mmr_rerank(candidates, k=5, lambda_=0.5)
        MemoryItem 实际字段：content, score, created_at, category
        """
        from memory.mmr import mmr_rerank, MemoryItem
        import datetime

        now = datetime.datetime.now().isoformat()
        items = [
            MemoryItem(content="用户喜欢 Python 编程", score=0.9, created_at=now),
            MemoryItem(content="用户叫 Allen", score=0.8, created_at=now),
            MemoryItem(content="项目名称是 my_openclaw", score=0.7, created_at=now),
            MemoryItem(content="用户偏好代码注释用中文", score=0.6, created_at=now),
        ]
        result = mmr_rerank(items, k=2, lambda_=0.5)
        assert isinstance(result, list)
        assert len(result) <= 2  # 对应测试手册模块07步骤4

    def test_mmr_rerank_empty_input(self):
        """mmr_rerank 空输入返回空列表，不报错。"""
        from memory.mmr import mmr_rerank
        result = mmr_rerank([], k=5)
        assert result == []

    def test_text_similarity_same_text(self):
        """相同文本相似度为 1.0。"""
        from memory.mmr import text_similarity
        score = text_similarity("hello world", "hello world")
        assert score == pytest.approx(1.0, abs=0.01)  # 对应测试手册模块07步骤5

    def test_text_similarity_different_text(self):
        """不同文本相似度 < 1.0。"""
        from memory.mmr import text_similarity
        score = text_similarity("苹果是水果", "汽车需要加油")
        assert score < 1.0

    def test_temporal_decay_module_importable(self):
        """时间衰减模块可以被正常导入。"""
        import importlib
        mod = importlib.import_module("memory.temporal_decay")
        assert mod is not None  # 对应测试手册模块07步骤4


@pytest.mark.mock
class TestMemoryFiles:
    """记忆文件的格式与结构测试。"""

    def test_memory_md_exists(self):
        """MEMORY.md 记忆文件存在于 memory/ 目录。"""
        memory_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "memory"
        )
        md_files = [f for f in os.listdir(memory_dir) if f.endswith(".md")]
        assert len(md_files) > 0, "memory/ 目录下应有 .md 记忆文件"  # 对应测试手册模块07步骤1

    def test_memory_md_readable(self):
        """MEMORY.md 可读，内容是合法文本。"""
        memory_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "memory", "MEMORY.md"
        )
        if not os.path.exists(memory_path):
            pytest.skip("MEMORY.md 不存在，跳过")
        content = open(memory_path, encoding="utf-8").read()
        assert isinstance(content, str)
        assert len(content) >= 0  # 文件可读即可
