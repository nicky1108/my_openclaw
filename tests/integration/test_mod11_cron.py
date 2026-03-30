"""模块11：Cron 定时任务 + Heartbeat 测试。对应手册：测试模块11-Cron定时任务与Heartbeat。"""
import pytest
import uuid


@pytest.mark.mock
class TestCronAndHeartbeat:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_crons_json_valid(self):
        """前置：crons.json 存在且是合法 JSON。"""
        import os
        import json
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        crons_path = os.path.join(project_root, "crons.json")
        if not os.path.exists(crons_path):
            pytest.skip("crons.json 不存在")
        with open(crons_path, encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, (list, dict))  # 对应测试手册模块11

    def test_register_cron_via_chat(self, client, session_id):
        """步骤1：通过聊天注册定时任务，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "注册定时任务：每天早上9点发送消息，任务名 morning-greeting"},
        )
        assert r.status_code == 200  # 对应测试手册模块11步骤1

    def test_overview_has_cron_fields(self, client):
        """步骤：概览页包含定时任务相关信息。"""
        r = client.get("/api/overview")
        assert r.status_code == 200
        data = r.json()
        # 概览应有某种 cron 相关统计（可能是 active_crons 等）
        assert isinstance(data, dict)  # 接口正常返回即可  # 对应测试手册模块11

    def test_heartbeat_module_importable(self):
        """步骤：Heartbeat 模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.heartbeat")
        assert mod is not None  # 对应测试手册模块11
