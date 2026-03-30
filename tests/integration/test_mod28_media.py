"""模块28：多媒体理解测试。对应手册：测试模块28-多媒体理解。"""
import pytest
import uuid
import os


@pytest.mark.mock
class TestMediaUnderstanding:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_analyze_image_request(self, client, session_id):
        """步骤1：图片分析工具请求，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用 analyze_image 工具分析 /tmp/test.jpg，描述图片内容"},
        )
        assert r.status_code == 200  # 对应测试手册模块28步骤1

    def test_transcribe_audio_request(self, client, session_id):
        """步骤4：音频转写工具请求，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用 transcribe_audio 工具转写 /tmp/test.mp3"},
        )
        assert r.status_code == 200  # 对应测试手册模块28步骤4

    def test_media_tools_dir_exists(self):
        """前置：tools/media 目录存在。"""
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        media_dir = os.path.join(project_root, "tools", "media")
        assert os.path.isdir(media_dir), "tools/media 目录应存在"  # 对应测试手册模块28

    def test_image_sanitization_importable(self):
        """前置：图片安全检测模块可正常导入。"""
        import importlib
        mod = importlib.import_module("agents.image_sanitization")
        assert mod is not None  # 对应测试手册模块28
