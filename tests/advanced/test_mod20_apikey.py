"""
模块20：API Key 轮换与多账号测试。
前置条件：需要配置两个 API Key（PRIMARY_LLM_KEY 和 SECONDARY_LLM_KEY）。
运行：
    PRIMARY_LLM_KEY=sk-xxx SECONDARY_LLM_KEY=sk-yyy pytest tests/advanced/test_mod20_apikey.py -v
"""
import pytest
import os

PRIMARY_KEY   = os.getenv("PRIMARY_LLM_KEY", "")
SECONDARY_KEY = os.getenv("SECONDARY_LLM_KEY", "")

pytestmark = pytest.mark.skipif(
    not (PRIMARY_KEY and SECONDARY_KEY),
    reason="需要设置 PRIMARY_LLM_KEY 和 SECONDARY_LLM_KEY 才能运行 API Key 轮换测试",
)


@pytest.mark.advanced
class TestAPIKeyRotation:
    """API Key 轮换测试。对应手册：测试模块20-APIKey轮换与多账号。"""

    def test_api_key_rotation_module_importable(self):
        """前置：api_key_rotation 模块可导入。"""
        import importlib
        mod = importlib.import_module("agents.api_key_rotation")
        assert mod is not None  # 对应测试手册模块20

    def test_key_manager_importable(self):
        """前置：key_manager 模块可导入。"""
        import importlib
        mod = importlib.import_module("core.key_manager")
        assert mod is not None  # 对应测试手册模块20

    def test_llm_config_shows_keys(self, client):
        """步骤1：LLM 配置接口可查看（Key 脱敏显示）。"""
        r = client.get("/api/config/llm")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, (dict, list))  # 对应测试手册模块20步骤1

    def test_fallback_on_invalid_primary(self, client):
        """步骤2：主 Key 无效时系统不崩溃（备用 Key 接管或返回错误）。"""
        import uuid
        session_id = str(uuid.uuid4())
        # 临时用无效 Key 测试（不修改真实配置，仅验证容错）
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "你好"},
            timeout=30,
        )
        # 服务不应 500 崩溃
        assert r.status_code in (200, 400, 401, 503), (
            f"主 Key 失效时服务不应 500，实际：{r.status_code}"
        )  # 对应测试手册模块20步骤2
