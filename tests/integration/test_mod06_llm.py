"""模块06：LLM 推理控制测试。对应手册：测试模块06-LLM推理控制。"""
import pytest
import uuid


@pytest.mark.mock
class TestLLMReasoningControl:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_llm_config_api_accessible(self, client):
        """步骤：LLM 配置 API 可访问，返回当前模型配置。"""
        r = client.get("/api/config/llm")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, (dict, list))  # 对应测试手册模块06

    def test_models_list_api(self, client):
        """步骤：模型列表 API 返回可用模型。"""
        r = client.get("/api/models")
        assert r.status_code == 200  # 对应测试手册模块06

    def test_set_thinking_mode_via_chat(self, client, session_id):
        """步骤：通过聊天设置 thinking 模式，接口不报错。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "把 thinking 模式设为 high"},
        )
        assert r.status_code == 200  # 对应测试手册模块06

    def test_enable_fast_mode_via_chat(self, client, session_id):
        """步骤：通过聊天开启 fast mode，接口不报错。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "开启 fast mode"},
        )
        assert r.status_code == 200  # 对应测试手册模块06

    def test_disable_fast_mode_via_chat(self, client, session_id):
        """步骤：通过聊天关闭 fast mode，接口不报错。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "关闭 fast mode"},
        )
        assert r.status_code == 200  # 对应测试手册模块06

    def test_chat_response_has_reply(self, client, session_id):
        """步骤：普通聊天回复不为 None（Streaming 链路正常）。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "你好"},
        )
        assert r.status_code == 200
        data = r.json()
        assert data is not None  # 对应测试手册模块06
