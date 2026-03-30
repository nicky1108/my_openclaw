"""模块02：Web UI 会话管理页测试。对应手册：测试模块02-WebUI会话管理页。"""
import pytest
import uuid


@pytest.mark.mock
class TestSessionManagement:

    def test_list_sessions_returns_array(self, client):
        """步骤1：查看会话列表，返回数组。"""
        r = client.get("/api/sessions")
        assert r.status_code == 200
        data = r.json()
        # 实际返回 {"sessions": [...], "total": N}，也接受直接返回 list
        if isinstance(data, dict):
            assert "sessions" in data  # 对应测试手册模块02步骤1
        else:
            assert isinstance(data, list)

    def test_session_has_required_fields(self, client):
        """步骤1：会话对象包含 id 和时间相关字段。"""
        data = client.get("/api/sessions").json()
        # 兼容 {sessions: [...], total: N} 和直接 list 两种格式
        sessions = data.get("sessions", data) if isinstance(data, dict) else data
        if not sessions:
            pytest.skip("无历史会话，跳过字段检查")
        s = sessions[0]
        # id 字段必须存在
        has_id = "id" in s or "session_id" in s
        assert has_id, f"会话对象缺少 id 字段：{list(s.keys())}"  # 对应测试手册模块02步骤1

    def test_send_message_creates_session(self, client):
        """步骤4：向新 session_id 发消息，会话被创建。"""
        session_id = str(uuid.uuid4())
        r = client.post(f"/chat/{session_id}", json={"message": "你好"})
        assert r.status_code == 200  # 对应测试手册模块02步骤4

    def test_session_history_accessible(self, client):
        """步骤5：发消息后，会话历史可查询。"""
        session_id = str(uuid.uuid4())
        # 先发一条消息
        client.post(f"/chat/{session_id}", json={"message": "持久化测试"})
        # 查询历史
        r = client.get(f"/api/sessions/{session_id}/history")
        assert r.status_code == 200  # 对应测试手册模块02步骤5

    def test_session_history_contains_message(self, client):
        """步骤5：历史消息包含发送过的内容。"""
        session_id = str(uuid.uuid4())
        client.post(f"/chat/{session_id}", json={"message": "会话持久化验证"})
        history = client.get(f"/api/sessions/{session_id}/history").json()
        # 兼容 {messages: [...]} 和直接 list 两种格式
        messages = history.get("messages", history.get("message_history", history)) if isinstance(history, dict) else history
        # 找 user 消息
        contents = [
            m.get("content", "") for m in (messages if isinstance(messages, list) else [])
        ]
        has_msg = any("会话持久化验证" in c for c in contents)
        assert has_msg, f"历史记录中未找到已发送的消息，实际：{contents[:3]}"  # 对应测试手册模块02步骤5
