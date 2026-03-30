"""模块08：会话进阶测试。对应手册：测试模块08-会话进阶。"""
import pytest
import uuid


@pytest.mark.mock
class TestSessionAdvanced:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_bootstrap_budget_api(self, client):
        """步骤：Bootstrap 预算 API 返回有效配置。"""
        r = client.get("/admin/bootstrap-budget")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, dict)  # 对应测试手册模块08

    def test_session_history_is_list(self, client, session_id):
        """步骤：发消息后会话历史返回列表格式。"""
        client.post(f"/chat/{session_id}", json={"message": "你好"})
        r = client.get(f"/api/sessions/{session_id}/history")
        assert r.status_code == 200
        data = r.json()
        # 实际返回 {"messages": [...]}，也接受直接返回 list
        if isinstance(data, dict):
            assert "messages" in data  # 对应测试手册模块08
        else:
            assert isinstance(data, list)

    def test_context_prompt_size_query(self, client, session_id):
        """步骤5：查询 System Prompt 大小，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "System Prompt 有多大"},
        )
        assert r.status_code == 200  # 对应测试手册模块08步骤5

    def test_long_conversation_no_crash(self, client, session_id):
        """步骤：多轮对话不崩溃（消息队列正常处理）。"""
        for i in range(5):
            r = client.post(
                f"/chat/{session_id}",
                json={"message": f"第 {i+1} 轮对话测试"},
            )
            assert r.status_code == 200  # 对应测试手册模块08
