"""
模块23：Gmail Hook 触发测试。
前置条件：需要真实 Gmail 账号并完成 OAuth 授权。
运行：
    GMAIL_CREDENTIALS_PATH=/path/to/credentials.json pytest tests/advanced/test_mod23_gmail.py -v
"""
import pytest
import os

GMAIL_CREDENTIALS = os.getenv("GMAIL_CREDENTIALS_PATH", "")

pytestmark = pytest.mark.skipif(
    not GMAIL_CREDENTIALS,
    reason="需要设置 GMAIL_CREDENTIALS_PATH 才能运行 Gmail Hook 测试",
)


@pytest.mark.advanced
class TestGmailHook:
    """Gmail Hook 触发测试。对应手册：测试模块23-GmailHook触发。"""

    def test_gmail_credentials_file_exists(self):
        """前置：Gmail 凭证文件存在。"""
        assert os.path.exists(GMAIL_CREDENTIALS), (
            f"Gmail 凭证文件不存在：{GMAIL_CREDENTIALS}"
        )  # 对应测试手册模块23

    def test_gmail_hook_config_in_hooks(self, client):
        """步骤：Gmail Hook 配置可在 Hooks 列表中查到。"""
        r = client.get("/admin/hooks")
        assert r.status_code == 200
        hooks = r.json()
        hook_names = [h.get("name", "") + h.get("type", "") for h in hooks]
        gmail_present = any("gmail" in n.lower() for n in hook_names)
        assert gmail_present, (
            f"Gmail Hook 未配置，已有 Hooks：{hook_names}"
        )  # 对应测试手册模块23

    def test_channels_config_has_gmail(self, client):
        """步骤：渠道配置包含 Gmail 渠道。"""
        r = client.get("/api/config/channels")
        assert r.status_code == 200
        data = r.json()
        channels = data if isinstance(data, list) else data.get("channels", [])
        channel_types = [c.get("type", "") for c in channels]
        assert any("gmail" in t.lower() for t in channel_types), (
            f"渠道配置中无 Gmail，实际渠道：{channel_types}"
        )  # 对应测试手册模块23
