"""模块07：记忆系统集成测试。对应手册：测试模块07-记忆系统。"""
import pytest
import uuid


@pytest.mark.mock
class TestMemorySystem:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_manual_memory_write_via_chat(self, client, session_id):
        """步骤3：用户主动说'帮我记住'，接口正常返回。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "帮我记住：我喜欢代码注释用中文，变量名用英文"},
        )
        assert r.status_code == 200  # 对应测试手册模块07步骤3

    def test_memory_search_via_chat(self, client, session_id):
        """步骤4：搜索记忆，接口正常返回。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "搜索记忆里关于我代码风格的记录"},
        )
        assert r.status_code == 200  # 对应测试手册模块07步骤4

    def test_memory_summary_update_via_chat(self, client, session_id):
        """步骤7：更新长期记忆摘要，接口正常返回。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "更新长期记忆摘要"},
        )
        assert r.status_code == 200  # 对应测试手册模块07步骤7

    def test_memory_md_files_exist(self):
        """步骤1：memory/ 目录下有记忆文件。"""
        import os
        memory_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "memory"
        )
        assert os.path.isdir(memory_dir), "memory/ 目录应存在"
        # 有 .md 记忆文件或日志文件
        files = os.listdir(memory_dir)
        has_memory_files = any(
            f.endswith(".md") or f.endswith(".json") or f.endswith(".jsonl")
            for f in files
        )
        assert has_memory_files, f"memory/ 目录应有记忆文件，实际：{files}"  # 对应测试手册模块07步骤1

    def test_context_summary_query(self, client, session_id):
        """步骤5：查询上下文使用量，接口不报错。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "上下文窗口用了多少"},
        )
        assert r.status_code == 200  # 对应测试手册模块07步骤5
