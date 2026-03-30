"""模块14：身份系统测试。对应手册：测试模块14-身份系统。"""
import pytest
import uuid


@pytest.mark.mock
class TestIdentitySystem:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_identity_module_importable(self):
        """前置：identity 模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.identity")
        assert mod is not None  # 对应测试手册模块14

    def test_soul_md_exists(self):
        """前置：SOUL.md Agent 行为准则文件存在。"""
        import os
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        soul_path = os.path.join(project_root, "SOUL.md")
        assert os.path.exists(soul_path), "SOUL.md 应存在"  # 对应测试手册模块14

    def test_rename_via_chat(self, client, session_id):
        """步骤1：通过聊天修改 Agent 名字，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "把你的名字改为智晶，emoji 用 💎"},
        )
        assert r.status_code == 200  # 对应测试手册模块14步骤1

    def test_set_prefix_via_chat(self, client, session_id):
        """步骤2：通过聊天设置回复前缀，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "把回复前缀设置为【智晶】"},
        )
        assert r.status_code == 200  # 对应测试手册模块14步骤2

    def test_human_delay_via_chat(self, client, session_id):
        """步骤3：通过聊天开启 human delay，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "开启 human delay，延迟 1~3 秒"},
        )
        assert r.status_code == 200  # 对应测试手册模块14步骤3

    def test_ask_name_via_chat(self, client, session_id):
        """步骤：询问 Agent 名字，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "你叫什么名字？"},
        )
        assert r.status_code == 200  # 对应测试手册模块14
