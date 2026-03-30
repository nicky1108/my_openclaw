"""模块17：群聊与消息处理测试。对应手册：测试模块17-群聊与消息处理。"""
import pytest
import uuid


@pytest.mark.mock
class TestGroupAndMessageProcessing:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_no_reply_token(self, client, session_id):
        """步骤3：[NO_REPLY] 标记的消息，接口返回 200（Agent 静默处理）。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "[NO_REPLY] 这条消息不需要你回复"},
        )
        assert r.status_code == 200  # 对应测试手册模块17步骤3

    def test_message_send_tool_via_chat(self, client, session_id):
        """步骤7：message_send 工具主动发消息，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "使用 message 工具，给我发一条测试消息"},
        )
        assert r.status_code == 200  # 对应测试手册模块17步骤7

    def test_group_chat_module_importable(self):
        """前置：group_chat 模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.group_chat")
        assert mod is not None  # 对应测试手册模块17

    def test_debounce_module_importable(self):
        """前置：debounce 防抖模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.debounce")
        assert mod is not None  # 对应测试手册模块17

    def test_dedup_module_importable(self):
        """前置：dedup 去重模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.dedup")
        assert mod is not None  # 对应测试手册模块17

    def test_regular_message_not_affected(self, client, session_id):
        """步骤：普通消息不受 NO_REPLY 影响，正常回复。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "你好"},
        )
        assert r.status_code == 200  # 对应测试手册模块17
