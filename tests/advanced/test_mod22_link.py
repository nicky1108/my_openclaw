"""
模块22：Link 理解测试。
前置条件：需要网络访问权限。
运行：pytest tests/advanced/test_mod22_link.py -v
"""
import pytest
import uuid


@pytest.mark.advanced
class TestLinkUnderstanding:
    """Link 理解测试。对应手册：测试模块22-Link理解。"""

    def test_link_understanding_module_importable(self):
        """前置：link_understanding 模块可导入。"""
        import importlib
        mod = importlib.import_module("tools.link_understanding")
        assert mod is not None  # 对应测试手册模块22

    def test_web_fetch_tool_importable(self):
        """前置：web_fetch 工具可导入。"""
        import importlib
        mod = importlib.import_module("tools.web_fetch")
        assert mod is not None  # 对应测试手册模块22

    def test_fetch_url_via_chat(self, client):
        """步骤：Agent 能抓取 URL 内容，接口返回 200。"""
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "抓取 https://example.com 页面，告诉我页面标题"},
            timeout=30,
        )
        assert r.status_code == 200  # 对应测试手册模块22

    def test_web_search_via_chat(self, client):
        """步骤：Agent 能执行 Web 搜索，接口返回 200。"""
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "搜索 Python 异步编程最佳实践"},
            timeout=30,
        )
        assert r.status_code == 200  # 对应测试手册模块22
