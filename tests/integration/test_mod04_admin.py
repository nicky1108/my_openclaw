"""模块04：管理页测试。对应手册：测试模块04-管理页。"""
import pytest


@pytest.mark.mock
class TestAdminPage:

    def test_admin_hooks_api(self, client):
        """步骤：Hooks 管理 API 可访问，返回 Hooks 列表。"""
        r = client.get("/admin/hooks")
        assert r.status_code == 200
        data = r.json()
        # 实际返回 {"handlers": {...}}，检查 handlers 字段存在
        if isinstance(data, dict):
            assert "handlers" in data  # 对应测试手册模块04
        else:
            assert isinstance(data, list)

    def test_admin_hooks_stats_api(self, client):
        """步骤：Hooks 统计 API 可访问。"""
        r = client.get("/admin/hooks/stats")
        assert r.status_code == 200  # 对应测试手册模块04

    def test_admin_channels_api(self, client):
        """步骤：渠道管理 API 可访问，返回渠道列表。"""
        r = client.get("/admin/channels")
        assert r.status_code == 200
        data = r.json()
        # 实际返回 {"channels": [...]}，检查 channels 字段存在
        if isinstance(data, dict):
            assert "channels" in data  # 对应测试手册模块04
        else:
            assert isinstance(data, list)

    def test_bootstrap_budget_api(self, client):
        """步骤：Bootstrap 预算 API 可访问。"""
        r = client.get("/admin/bootstrap-budget")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, dict)  # 对应测试手册模块04

    def test_skills_page_api(self, client):
        """步骤：Skills 列表页 API（GET /skills）可访问。"""
        r = client.get("/skills")
        assert r.status_code == 200  # 对应测试手册模块04

    def test_llm_config_api(self, client):
        """步骤：LLM 配置 API 可访问，返回配置对象。"""
        r = client.get("/api/config/llm")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, (dict, list))  # 对应测试手册模块04

    def test_usage_api(self, client):
        """步骤：Usage 用量统计 API 可访问。"""
        r = client.get("/api/usage")
        assert r.status_code == 200  # 对应测试手册模块04
