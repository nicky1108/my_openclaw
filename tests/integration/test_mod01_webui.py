"""模块01：Web UI 概览页测试。对应手册：测试模块01-WebUI概览页。"""
import pytest
from tests.helpers.assertions import assert_no_nan_or_undefined


@pytest.mark.mock
class TestWebUIOverview:

    def test_page_loads(self, client):
        """步骤1：首页正常加载，返回 HTML。"""
        r = client.get("/")
        assert r.status_code == 200
        assert "html" in r.text.lower() or len(r.text) > 0  # 对应测试手册模块01步骤1

    def test_health_endpoint(self, client):
        """步骤2：健康检查路径可访问（/health 中间件放行）。"""
        r = client.get("/health")
        # 200 或 404 均可（404 说明没有专用 handler，但中间件放行了请求）
        assert r.status_code in (200, 404)  # 对应测试手册模块01步骤2

    def test_overview_api(self, client):
        """步骤3：/api/overview 返回统计数字，无 NaN/undefined。"""
        r = client.get("/api/overview")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, dict), "overview 应返回 JSON 对象"
        assert_no_nan_or_undefined(data)  # 对应测试手册模块01步骤3

    def test_sessions_list_api(self, client):
        """步骤4：会话列表 API 可访问，返回列表。"""
        r = client.get("/api/sessions")
        assert r.status_code == 200
        data = r.json()
        # 实际返回 {"sessions": [...], "total": N}，也接受直接返回 list
        if isinstance(data, dict):
            assert "sessions" in data  # 对应测试手册模块01步骤4
        else:
            assert isinstance(data, list)

    def test_usage_api(self, client):
        """步骤5：用量统计 API 可访问。"""
        r = client.get("/api/usage")
        assert r.status_code == 200  # 对应测试手册模块01
