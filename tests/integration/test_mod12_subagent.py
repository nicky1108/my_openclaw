"""模块12：子代理测试。对应手册：测试模块12-子代理与agents_list。"""
import pytest
import uuid


@pytest.mark.mock
class TestSubAgents:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_spawn_agent_via_chat(self, client, session_id):
        """步骤1：串行子代理，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用子代理帮我读取 /tmp/hello.txt 内容并转换为大写"},
        )
        assert r.status_code == 200  # 对应测试手册模块12步骤1

    def test_spawn_agents_parallel_via_chat(self, client, session_id):
        """步骤2：并行子代理，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "同时派出3个子代理并发执行三个文件操作任务"},
        )
        assert r.status_code == 200  # 对应测试手册模块12步骤2

    def test_agents_list_via_chat(self, client, session_id):
        """步骤4：agents_list 工具调用，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "列出当前所有在线的 Agent 实例"},
        )
        assert r.status_code == 200  # 对应测试手册模块12步骤4

    def test_spawn_tools_importable(self):
        """前置：spawn_tools 模块可正常导入。"""
        import importlib
        mod = importlib.import_module("tools.spawn_tools")
        assert mod is not None  # 对应测试手册模块12

    def test_agent_registry_importable(self):
        """前置：agent_registry 模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.agent_registry")
        assert mod is not None  # 对应测试手册模块12
