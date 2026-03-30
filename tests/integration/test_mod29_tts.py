"""模块29：TTS 语音输出测试。对应手册：测试模块29-TTS语音输出。"""
import pytest
import uuid
import os


@pytest.mark.mock
class TestTTSOutput:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_tts_speak_request(self, client, session_id):
        """步骤1：tts_speak 工具请求，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用 tts_speak 工具朗读：你好，我是 AI 助手"},
        )
        assert r.status_code == 200  # 对应测试手册模块29步骤1

    def test_tts_engine_query(self, client, session_id):
        """步骤：询问 TTS 引擎信息，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "当前使用的 TTS 引擎是什么？"},
        )
        assert r.status_code == 200  # 对应测试手册模块29

    def test_tts_tools_dir_exists(self):
        """前置：tools/tts 目录存在。"""
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        tts_dir = os.path.join(project_root, "tools", "tts")
        assert os.path.isdir(tts_dir), "tools/tts 目录应存在"  # 对应测试手册模块29

    def test_tts_with_speed_parameter(self, client, session_id):
        """步骤：tts_speak 携带 speed 参数，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用 tts_speak 工具朗读：测试语速，speed 设为 1.5"},
        )
        assert r.status_code == 200  # 对应测试手册模块29
