"""
L1 单元测试：Mock LLM 剧本校验。
验证 mock_llm.py 的关键词匹配逻辑，确保剧本表正确。
"""
import pytest


@pytest.mark.mock
class TestMockLLMScenarios:
    """Mock LLM 关键词匹配逻辑测试。"""

    def test_match_tool_call_keyword(self):
        """'帮我记住' 关键词匹配到 memory_write 工具调用。"""
        from tests.helpers.mock_llm import match_scenario
        result = match_scenario("帮我记住：代码注释用中文")
        assert result["type"] == "tool_call"
        assert result["tool_name"] == "memory_write"  # 对应模块07

    def test_match_text_reply_keyword(self):
        """'你好' 关键词匹配到文字回复。"""
        from tests.helpers.mock_llm import match_scenario
        result = match_scenario("你好，请问你是谁？")
        assert result["type"] == "text"
        assert "my_openclaw" in result["content"]

    def test_default_response_for_unknown(self):
        """未知消息返回默认回复，不报错。"""
        from tests.helpers.mock_llm import match_scenario
        result = match_scenario("这是一条完全随机的测试消息 xyz_123_abc")
        assert result is not None
        assert result["type"] in ("text", "tool_call", "no_reply")

    def test_mock_client_complete(self):
        """MockLLMClient.complete() 返回 MockLLMResponse，不报错。"""
        from tests.helpers.mock_llm import MockLLMClient
        client = MockLLMClient()
        messages = [{"role": "user", "content": "你好"}]
        response = client.complete(messages)
        assert response is not None
        assert response.type in ("text", "tool_call", "no_reply")

    def test_mock_client_call_count(self):
        """MockLLMClient 正确统计调用次数。"""
        from tests.helpers.mock_llm import MockLLMClient
        client = MockLLMClient()
        assert client.call_count == 0
        client.complete([{"role": "user", "content": "test"}])
        assert client.call_count == 1
        client.complete([{"role": "user", "content": "test2"}])
        assert client.call_count == 2

    def test_tool_call_response_has_tool_calls(self):
        """工具调用类响应包含 tool_calls 列表。"""
        from tests.helpers.mock_llm import match_scenario, MockLLMResponse
        scenario = match_scenario("帮我记住什么")
        response = MockLLMResponse(scenario)
        assert len(response.tool_calls) > 0
        assert response.tool_calls[0]["name"] == "memory_write"

    def test_no_reply_scenario(self):
        """[NO_REPLY] 标记消息匹配 no_reply 类型。"""
        from tests.helpers.mock_llm import match_scenario
        result = match_scenario("[NO_REPLY] 这条不需要回复")
        assert result["type"] == "no_reply"
