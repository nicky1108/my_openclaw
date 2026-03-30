"""
模块24：Pairing 设备配对 + Session Lock 测试。
前置条件：无特殊要求。
运行：pytest tests/advanced/test_mod24_pairing.py -v
"""
import pytest
import uuid
import threading


@pytest.mark.advanced
class TestPairingAndSessionLock:
    """Pairing 和 Session Lock 测试。对应手册：测试模块24-Pairing与SessionLock。"""

    def test_pairing_manager_importable(self):
        """前置：pairing_manager 模块可导入。"""
        import importlib
        mod = importlib.import_module("pairing.pairing_manager")
        assert mod is not None  # 对应测试手册模块24

    def test_pairing_request_endpoint(self, client):
        """步骤：Pairing 请求端点（POST /pairing/request）存在。"""
        r = client.post("/pairing/request", json={"device_name": "test-device"})
        # 200/201/422/401 均说明端点存在
        assert r.status_code != 404, "Pairing 请求端点不存在"  # 对应测试手册模块24

    def test_pairing_devices_list(self, client):
        """步骤：已配对设备列表（GET /pairing/devices）可访问。"""
        r = client.get("/pairing/devices")
        assert r.status_code in (200, 401, 403), (
            f"设备列表端点应存在，实际状态码：{r.status_code}"
        )  # 对应测试手册模块24

    def test_session_lock_concurrent_messages(self, client):
        """步骤：Session Lock 防止并发写入冲突（两条消息都被处理，不崩溃）。"""
        session_id = str(uuid.uuid4())
        results = []
        errors = []

        def send_message(content):
            try:
                r = client.post(
                    f"/chat/{session_id}",
                    json={"message": content},
                    timeout=15,
                )
                results.append(r.status_code)
            except Exception as e:
                errors.append(str(e))

        threads = [
            threading.Thread(target=send_message, args=(f"并发测试消息 {i}",))
            for i in range(2)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)

        assert len(errors) == 0, f"并发请求出现错误：{errors}"
        # 两条消息都应被处理
        assert len(results) == 2, f"部分请求未完成：{results}"  # 对应测试手册模块24
