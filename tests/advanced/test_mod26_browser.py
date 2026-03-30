"""
模块26：Browser 工具测试（Playwright）。
前置条件：需要安装 Playwright 和 Chromium。
    pip install playwright
    playwright install chromium

运行：pytest tests/advanced/test_mod26_browser.py -v
"""
import pytest
import uuid

# 检查 Playwright 是否可用
try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not PLAYWRIGHT_AVAILABLE,
    reason="需要安装 playwright（pip install playwright && playwright install chromium）",
)


@pytest.mark.advanced
class TestBrowserTools:
    """Browser 工具测试。对应手册：测试模块26-Browser工具。"""

    def test_browser_tools_dir_exists(self):
        """前置：tools/browser 目录存在。"""
        import os
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        browser_dir = os.path.join(project_root, "tools", "browser")
        assert os.path.isdir(browser_dir), "tools/browser 目录应存在"  # 对应测试手册模块26

    def test_playwright_chromium_available(self):
        """前置：Playwright Chromium 可以启动。"""
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            assert browser is not None
            browser.close()  # 对应测试手册模块26

    def test_browser_navigate_via_chat(self, client):
        """步骤1：通过聊天触发浏览器导航，接口返回 200。"""
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用浏览器打开 https://example.com，告诉我页面标题"},
            timeout=60,
        )
        assert r.status_code == 200  # 对应测试手册模块26步骤1

    def test_browser_screenshot_via_chat(self, client):
        """步骤2：通过聊天截图，接口返回 200。"""
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "截取 https://example.com 的页面截图"},
            timeout=60,
        )
        assert r.status_code == 200  # 对应测试手册模块26步骤2
