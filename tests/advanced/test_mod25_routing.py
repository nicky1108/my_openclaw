"""
模块25：多 Agent 路由 + Model Catalog 测试。
前置条件：需要配置多个可用模型。
运行：pytest tests/advanced/test_mod25_routing.py -v
"""
import pytest
import uuid


@pytest.mark.advanced
class TestMultiAgentRouting:
    """多 Agent 路由和 Model Catalog 测试。对应手册：测试模块25-多Agent路由与ModelCatalog。"""

    def test_routing_module_importable(self):
        """前置：routing 模块可导入。"""
        import importlib
        mod = importlib.import_module("routing.router")
        assert mod is not None  # 对应测试手册模块25

    def test_model_catalog_importable(self):
        """前置：model_catalog 模块可导入。"""
        import importlib
        mod = importlib.import_module("agents.model_catalog")
        assert mod is not None  # 对应测试手册模块25

    def test_models_list_api(self, client):
        """步骤：Model Catalog API（GET /api/models）返回可用模型列表。"""
        r = client.get("/api/models")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list), "Model Catalog 应返回列表"  # 对应测试手册模块25

    def test_models_find_api(self, client):
        """步骤：Model 查找 API（GET /api/models/find）可访问。"""
        r = client.get("/api/models/find")
        assert r.status_code in (200, 422), (
            f"模型查找接口应存在，实际：{r.status_code}"
        )  # 对应测试手册模块25

    def test_chat_uses_configured_model(self, client):
        """步骤：聊天接口使用已配置的模型，不报 500。"""
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "你好"},
        )
        assert r.status_code == 200  # 对应测试手册模块25
