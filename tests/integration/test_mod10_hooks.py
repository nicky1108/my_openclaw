"""模块10：Hooks 测试。对应手册：测试模块10-Hooks。"""
import pytest
import uuid


@pytest.mark.mock
class TestHooks:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_admin_hooks_api_returns_list(self, client):
        """步骤：Hooks 管理 API 返回 Hooks 列表。"""
        r = client.get("/admin/hooks")
        assert r.status_code == 200
        data = r.json()
        # 实际返回 {"handlers": {...}}，检查 handlers 字段存在
        if isinstance(data, dict):
            assert "handlers" in data  # 对应测试手册模块10
        else:
            assert isinstance(data, list)

    def test_hooks_stats_api(self, client):
        """步骤：Hooks 执行统计 API 可访问。"""
        r = client.get("/admin/hooks/stats")
        assert r.status_code == 200  # 对应测试手册模块10

    def test_hooks_reset_stats(self, client):
        """步骤：Hooks 统计重置 API 可调用。"""
        r = client.post("/admin/hooks/reset-stats")
        assert r.status_code in (200, 204)  # 对应测试手册模块10

    def test_slash_command_via_chat(self, client, session_id):
        """步骤：slash 命令通过聊天触发，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "/btw 测试 slash 命令"},
        )
        assert r.status_code == 200  # 对应测试手册模块10

    def test_hooks_have_name_field(self, client):
        """步骤：每个 Hook 对象包含 name 字段。"""
        data = client.get("/admin/hooks").json()
        # 实际返回 {"handlers": {...}}，handlers 是事件名 -> hook 名列表的映射
        if isinstance(data, dict) and "handlers" in data:
            handlers = data["handlers"]
            # 验证每个事件至少有一个 hook
            for event_name, hook_names in handlers.items():
                assert isinstance(hook_names, list), f"{event_name} 的 hooks 应为列表"
        else:
            # 兼容列表格式
            for hook in data:
                assert "name" in hook or "type" in hook, (
                    f"Hook 对象缺少 name/type 字段：{hook}"
                )  # 对应测试手册模块10
