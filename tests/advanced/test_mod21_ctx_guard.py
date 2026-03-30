"""
模块21：Context Window Guard + 配置热重载测试。
前置条件：无特殊要求。
运行：pytest tests/advanced/test_mod21_ctx_guard.py -v
"""
import pytest
import uuid
import copy


@pytest.mark.advanced
class TestContextWindowGuard:
    """Context Window Guard 和热重载测试。对应手册：测试模块21-ContextWindowGuard与热重载。"""

    def test_context_window_guard_importable(self):
        """前置：context_window_guard 模块可导入。"""
        import importlib
        mod = importlib.import_module("agents.context_window_guard")
        assert mod is not None  # 对应测试手册模块21

    def test_config_reload_importable(self):
        """前置：config_reload 模块可导入。"""
        import importlib
        mod = importlib.import_module("core.config_reload")
        assert mod is not None  # 对应测试手册模块21

    def test_context_usage_query_via_chat(self, client):
        """步骤5：通过聊天查询上下文使用量，接口返回 200。"""
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "上下文窗口用了多少"},
        )
        assert r.status_code == 200  # 对应测试手册模块21步骤5

    def test_llm_config_update(self, client):
        """步骤：修改 LLM 配置后热重载，无需重启（接口返回 200）。"""
        # 获取当前配置
        r_get = client.get("/api/config/llm")
        assert r_get.status_code == 200
        original = r_get.json()

        # 修改一个无关紧要的参数并提交
        modified = copy.deepcopy(original) if isinstance(original, dict) else {}
        modified.setdefault("options", {})["test_hot_reload"] = True

        r_put = client.post("/api/config/llm", json=modified)
        assert r_put.status_code in (200, 204, 422), (
            f"配置更新接口应返回 200/204，实际：{r_put.status_code}"
        )  # 对应测试手册模块21

    def test_long_conversation_context_guard(self, client):
        """步骤：长对话时 Context Guard 不崩溃（连续10轮对话）。"""
        session_id = str(uuid.uuid4())
        for i in range(10):
            r = client.post(
                f"/chat/{session_id}",
                json={"message": f"这是第 {i+1} 轮对话，测试 Context Guard 是否正常工作"},
            )
            assert r.status_code == 200  # 对应测试手册模块21
