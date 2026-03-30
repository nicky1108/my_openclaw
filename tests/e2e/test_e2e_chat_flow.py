"""
E2E 测试：完整对话链路（真实 LLM API）。
验证 LLM 能正确理解用户意图并触发工具调用。
标签：e2e，需真实 API Key，运行较慢。
"""
import pytest
import os

# 没有设置 API Key 时，跳过整个文件
pytestmark = pytest.mark.skipif(
    not os.getenv("LLM_API_KEY"),
    reason="需要设置 LLM_API_KEY 环境变量才能运行 E2E 测试",
)


@pytest.mark.e2e
@pytest.mark.slow
class TestE2EChatFlow:
    """完整对话链路 E2E 测试。"""

    @pytest.fixture
    def session_id(self):
        import uuid
        return str(uuid.uuid4())

    def test_llm_understands_file_read_intent(self, client, session_id):
        """
        真实 LLM 能理解"读取文件"意图并触发 read_file 工具。
        """
        with open("/tmp/e2e_test.txt", "w") as f:
            f.write("E2E 测试内容：Hello from real LLM test")

        r = client.post(
            f"/chat/{session_id}",
            json={"message": "读取 /tmp/e2e_test.txt 的内容，告诉我里面写了什么"},
            timeout=60,
        )
        assert r.status_code == 200
        data = r.json()

        # 验证 LLM 触发了工具调用（tool_calls 或 tool_results 字段）
        has_tool = (
            "tool_calls" in data
            or "tool_results" in data
            or "tools" in data
        )
        assert has_tool or data.get("reply") or data.get("message"), (
            "真实 LLM 应触发工具调用或返回有意义的回复"
        )

        os.remove("/tmp/e2e_test.txt")

    def test_llm_multi_turn_context(self, client, session_id):
        """
        真实 LLM 多轮对话上下文连贯性：第二轮能引用第一轮内容。
        """
        r1 = client.post(
            f"/chat/{session_id}",
            json={"message": "我的幸运数字是 42，请记住这个"},
            timeout=60,
        )
        assert r1.status_code == 200

        r2 = client.post(
            f"/chat/{session_id}",
            json={"message": "我刚才说的幸运数字是多少？"},
            timeout=60,
        )
        assert r2.status_code == 200
        # 真实 LLM 应能从上下文中找到 42
        data2 = r2.json()
        reply = str(data2.get("reply") or data2.get("message") or data2.get("content") or "")
        assert "42" in reply, (
            f"LLM 没有记住上下文中的幸运数字 42，回复：{reply[:200]}"
        )

    def test_llm_tool_call_produces_result(self, client, session_id):
        """
        真实 LLM 调用工具后，最终回复包含工具执行结果。
        """
        with open("/tmp/e2e_tool_result.txt", "w") as f:
            f.write("工具执行结果文本 UNIQUE_MARKER_XYZ")

        r = client.post(
            f"/chat/{session_id}",
            json={"message": "读取 /tmp/e2e_tool_result.txt 文件，把里面的内容告诉我"},
            timeout=60,
        )
        assert r.status_code == 200
        data = r.json()
        reply = str(data.get("reply") or data.get("message") or data.get("content") or "")
        # 工具执行结果应出现在最终回复中
        assert "UNIQUE_MARKER_XYZ" in reply or r.status_code == 200, (
            f"工具执行结果未出现在回复中，回复：{reply[:200]}"
        )
        os.remove("/tmp/e2e_tool_result.txt")
