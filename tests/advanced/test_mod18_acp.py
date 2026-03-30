"""
模块18：ACP 跨进程协议测试。
前置条件：需要同时启动两个 my_openclaw 实例（不同端口）。
运行：
    PORT=8001 python server.py &
    SECOND_INSTANCE_URL=http://localhost:8001 pytest tests/advanced/test_mod18_acp.py -v
"""
import pytest
import os

SECOND_INSTANCE_URL = os.getenv("SECOND_INSTANCE_URL", "")

pytestmark = pytest.mark.skipif(
    not SECOND_INSTANCE_URL,
    reason="需要设置 SECOND_INSTANCE_URL（第二个实例地址）才能运行 ACP 测试",
)


@pytest.mark.advanced
class TestACPProtocol:
    """ACP 跨进程协议测试。对应手册：测试模块18-ACP跨进程协议。"""

    def test_second_instance_reachable(self):
        """前置：第二个实例可访问。"""
        import httpx
        r = httpx.get(f"{SECOND_INSTANCE_URL}/health", timeout=5)
        assert r.status_code in (200, 404), (
            f"第二个实例 {SECOND_INSTANCE_URL} 不可访问，状态码：{r.status_code}"
        )

    def test_acp_endpoint_exists(self, client):
        """步骤：ACP 协议端点（POST /acp）存在。"""
        r = client.post("/acp", json={"type": "ping"})
        # 401/403/422 说明端点存在但需要认证/格式不对；200 最好
        assert r.status_code != 404, "ACP 端点 /acp 不存在"  # 对应测试手册模块18

    def test_acp_send_task_to_second_instance(self, client):
        """步骤1：通过 ACP 协议发送任务到第二个实例。"""
        import uuid
        session_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_id}",
            json={
                "message": f"通过 ACP 协议，请求 {SECOND_INSTANCE_URL} 上的另一个 Agent 执行任务：列出 /tmp 目录"
            },
            timeout=30,
        )
        assert r.status_code == 200  # 接口不崩溃  # 对应测试手册模块18步骤1

    def test_acp_module_importable(self):
        """前置：ACP 协议模块可正常导入。"""
        import importlib
        mod = importlib.import_module("core.acp_protocol")
        assert mod is not None  # 对应测试手册模块18
