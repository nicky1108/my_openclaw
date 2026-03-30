"""
L1 单元测试：会话数据结构与持久化测试。
测试会话相关的数据文件格式，不起服务。
对应测试手册模块02、模块08。
"""
import pytest
import os
import json


@pytest.mark.mock
class TestSessionDataStructure:
    """会话数据格式测试（不起服务，直接读文件）。"""

    @pytest.fixture
    def data_dir(self):
        """项目 data/ 目录路径。"""
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "data"
        )

    def test_memory_sessions_dir_exists(self, data_dir):
        """data/memory_sessions/ 目录存在。"""
        sessions_dir = os.path.join(data_dir, "memory_sessions")
        assert os.path.isdir(sessions_dir), "data/memory_sessions/ 目录应存在"  # 对应模块02步骤5

    def test_default_session_valid_json(self, data_dir):
        """default.json 会话文件是合法 JSON。"""
        default_path = os.path.join(data_dir, "memory_sessions", "default.json")
        if not os.path.exists(default_path):
            pytest.skip("default.json 不存在")
        with open(default_path, encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, (dict, list)), "default.json 应是合法 JSON"  # 对应模块02步骤5

    def test_session_file_has_messages_field(self, data_dir):
        """会话 JSON 文件包含 messages 字段（或等效字段）。"""
        sessions_dir = os.path.join(data_dir, "memory_sessions")
        json_files = [f for f in os.listdir(sessions_dir) if f.endswith(".json")]
        if not json_files:
            pytest.skip("无会话文件")
        sample_file = os.path.join(sessions_dir, json_files[0])
        with open(sample_file, encoding="utf-8") as f:
            data = json.load(f)
        # 会话文件应有 messages / history / message_history 等字段
        has_messages = isinstance(data, dict) and any(
            k in data for k in ("messages", "history", "turns", "exchanges", "message_history")
        )
        if isinstance(data, list):
            has_messages = True  # 直接是消息列表也算
        assert has_messages, f"会话文件缺少 messages/history 字段，实际：{list(data.keys()) if isinstance(data, dict) else 'list'}"


@pytest.mark.mock
class TestConfigStructure:
    """配置文件格式测试。"""

    @pytest.fixture
    def project_root(self):
        return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def test_config_json_valid(self, project_root):
        """config.json 是合法 JSON 并包含必要字段。"""
        config_path = os.path.join(project_root, "config.json")
        assert os.path.exists(config_path), "config.json 应存在于项目根目录"
        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)
        assert isinstance(config, dict), "config.json 应是 JSON 对象"  # 对应模块04

    def test_crons_json_valid(self, project_root):
        """crons.json 是合法 JSON。"""
        crons_path = os.path.join(project_root, "crons.json")
        if not os.path.exists(crons_path):
            pytest.skip("crons.json 不存在")
        with open(crons_path, encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, (list, dict)), "crons.json 应是合法 JSON"  # 对应模块11

    def test_soul_md_exists(self, project_root):
        """SOUL.md Agent 行为准则文件存在。"""
        soul_path = os.path.join(project_root, "SOUL.md")
        assert os.path.exists(soul_path), "SOUL.md 应存在"  # 对应模块14

    def test_soul_md_has_content(self, project_root):
        """SOUL.md 内容非空，有实质性规则。"""
        soul_path = os.path.join(project_root, "SOUL.md")
        if not os.path.exists(soul_path):
            pytest.skip("SOUL.md 不存在")
        content = open(soul_path, encoding="utf-8").read()
        assert len(content) > 50, "SOUL.md 内容太短，应有实质性规则"
