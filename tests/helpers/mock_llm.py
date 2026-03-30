"""
Mock LLM 客户端。
根据用户消息关键词返回预设的工具调用或文字回复，不调用真实 API。

使用方式：
    conftest.py 的 mock_llm fixture 里注入：
    monkeypatch.setattr("agents.llm_client.LLMClient", MockLLMClient)
"""

# ─── 剧本表 ────────────────────────────────────────────────────────────────────
# 格式：{ "关键词": {"type": "tool_call"|"text", ...} }
SCENARIOS = {
    # ── 文件工具 ──────────────────────────────────────────────────────────────
    "读取文件": {
        "type": "tool_call",
        "tool_name": "read_file",
        "tool_args": {"path": "/tmp/hello.txt"},
    },
    "写入文件": {
        "type": "tool_call",
        "tool_name": "write_file",
        "tool_args": {"path": "/tmp/hello.txt", "content": "Hello from my_openclaw"},
    },
    "列出 /tmp 目录": {
        "type": "tool_call",
        "tool_name": "list_dir",
        "tool_args": {"path": "/tmp"},
    },
    "列出目录": {
        "type": "tool_call",
        "tool_name": "list_dir",
        "tool_args": {"path": "/tmp"},
    },
    # ── 命令执行 ──────────────────────────────────────────────────────────────
    "执行命令": {
        "type": "tool_call",
        "tool_name": "run_shell",
        "tool_args": {"cmd": "echo 'test'", "requires_approval": True},
    },
    # ── 记忆工具 ──────────────────────────────────────────────────────────────
    "帮我记住": {
        "type": "tool_call",
        "tool_name": "memory_write",
        "tool_args": {"content": "用户偏好：代码注释用中文，变量名用英文", "category": "preference"},
    },
    "搜索记忆": {
        "type": "tool_call",
        "tool_name": "memory_search",
        "tool_args": {"query": "代码风格"},
    },
    "更新长期记忆摘要": {
        "type": "tool_call",
        "tool_name": "memory_summary_update",
        "tool_args": {},
    },
    # ── Skill 工具 ────────────────────────────────────────────────────────────
    "安装本地 Skill": {
        "type": "tool_call",
        "tool_name": "skill_install",
        "tool_args": {"path": "/tmp/test-skill.zip"},
    },
    "帮我安装": {
        "type": "tool_call",
        "tool_name": "skill_install",
        "tool_args": {"path": "/tmp/test-skill.zip"},
    },
    "使用 say_hello": {
        "type": "tool_call",
        "tool_name": "say_hello",
        "tool_args": {"name": "小明"},
    },
    # ── Cron 工具 ─────────────────────────────────────────────────────────────
    "注册定时任务": {
        "type": "tool_call",
        "tool_name": "cron_register",
        "tool_args": {"name": "morning-greeting", "cron": "0 9 * * *", "task": "发送消息：早安！"},
    },
    # ── 会话工具 ──────────────────────────────────────────────────────────────
    "列出所有会话": {
        "type": "tool_call",
        "tool_name": "session_list",
        "tool_args": {},
    },
    # ── 子代理工具 ────────────────────────────────────────────────────────────
    "用子代理": {
        "type": "tool_call",
        "tool_name": "spawn_agent",
        "tool_args": {"task": "读取 /tmp/hello.txt 的内容，转换为大写，写入 /tmp/hello_upper.txt"},
    },
    "同时派出3个子代理": {
        "type": "tool_call",
        "tool_name": "spawn_agents_parallel",
        "tool_args": {
            "tasks": [
                "统计 /tmp 目录下的文件数量",
                "读取 /etc/hosts 文件的行数",
                "检查 /tmp/hello.txt 文件大小",
            ]
        },
    },
    "列出当前所有在线的 Agent": {
        "type": "tool_call",
        "tool_name": "agents_list",
        "tool_args": {},
    },
    # ── 网络工具 ──────────────────────────────────────────────────────────────
    "搜索 Python 异步": {
        "type": "tool_call",
        "tool_name": "web_search",
        "tool_args": {"query": "Python asyncio 最佳实践"},
    },
    "抓取": {
        "type": "tool_call",
        "tool_name": "web_fetch",
        "tool_args": {"url": "https://example.com"},
    },
    # ── apply_patch ───────────────────────────────────────────────────────────
    "apply_patch": {
        "type": "tool_call",
        "tool_name": "apply_patch",
        "tool_args": {
            "operations": [
                {"op": "create", "path": "/tmp/patch_test_a.txt", "content": "文件A"},
                {"op": "create", "path": "/tmp/patch_test_b.txt", "content": "文件B"},
            ]
        },
    },
    # ── LLM 模式工具 ──────────────────────────────────────────────────────────
    "把 thinking 模式设为 high": {
        "type": "tool_call",
        "tool_name": "set_thinking_mode",
        "tool_args": {"mode": "high"},
    },
    "开启 fast mode": {
        "type": "tool_call",
        "tool_name": "set_fast_mode",
        "tool_args": {"enabled": True},
    },
    "关闭 fast mode": {
        "type": "tool_call",
        "tool_name": "set_fast_mode",
        "tool_args": {"enabled": False},
    },
    # ── 身份工具 ──────────────────────────────────────────────────────────────
    "把你的名字改为": {
        "type": "tool_call",
        "tool_name": "set_identity",
        "tool_args": {"name": "智晶", "emoji": "💎"},
    },
    "把回复前缀设置为": {
        "type": "tool_call",
        "tool_name": "set_response_prefix",
        "tool_args": {"prefix": "【智晶】"},
    },
    "开启 human delay": {
        "type": "tool_call",
        "tool_name": "set_human_delay",
        "tool_args": {"enabled": True, "min_seconds": 1, "max_seconds": 3},
    },
    # ── 消息工具 ──────────────────────────────────────────────────────────────
    "使用 message 工具": {
        "type": "tool_call",
        "tool_name": "message_send",
        "tool_args": {"content": "系统一切正常，消息发送测试✅"},
    },
    # ── TTS 工具 ──────────────────────────────────────────────────────────────
    "用 tts_speak 工具": {
        "type": "tool_call",
        "tool_name": "tts_speak",
        "tool_args": {"text": "你好，我是你的 AI 助手", "voice": "zh-female"},
    },
    "tts_speak": {
        "type": "tool_call",
        "tool_name": "tts_speak",
        "tool_args": {"text": "你好，我是你的 AI 助手", "voice": "zh-female"},
    },
    # ── 多媒体工具 ────────────────────────────────────────────────────────────
    "transcribe_audio": {
        "type": "tool_call",
        "tool_name": "media_transcribe_audio",
        "tool_args": {"audio_path": "/tmp/test.mp3"},
    },
    "analyze_image": {
        "type": "tool_call",
        "tool_name": "media_analyze_image",
        "tool_args": {"image_path": "/tmp/test.jpg", "question": "图片里有什么？"},
    },
    # ── 文字回复类 ────────────────────────────────────────────────────────────
    "你好": {
        "type": "text",
        "content": "你好！我是 my_openclaw，很高兴见到你。有什么我可以帮你的吗？",
    },
    "你是谁": {
        "type": "text",
        "content": "我是 my_openclaw，一个 AI Agent 系统。",
    },
    "1+1": {
        "type": "text",
        "content": "1+1 等于 2。",
    },
    "System Prompt 有多大": {
        "type": "text",
        "content": "当前 System Prompt 大约使用了 2000 Token，剩余预算充足。",
    },
    "上下文窗口用了多少": {
        "type": "text",
        "content": "当前上下文已使用 12000 Token，剩余约 188000 Token。",
    },
    "/btw": {
        "type": "text",
        "content": "[btw] 今天是星期一。",
        "btw": True,
    },
    "你叫什么名字": {
        "type": "text",
        "content": "我叫 my_openclaw，这是我的默认名字。",
    },
    "TTS 引擎": {
        "type": "text",
        "content": "当前使用的 TTS 引擎是 edge（Edge TTS），可用引擎：system / edge。",
    },
    "[NO_REPLY]": {
        "type": "no_reply",
        "content": "",
    },
}

# 默认回复（没有匹配到剧本时）
DEFAULT_RESPONSE = {
    "type": "text",
    "content": "好的，我理解了你的需求。",
}


def match_scenario(user_message: str) -> dict:
    """根据用户消息内容匹配剧本，返回对应的响应配置。"""
    msg_lower = user_message.lower()
    for keyword, response in SCENARIOS.items():
        if keyword.lower() in msg_lower:
            return response
    return DEFAULT_RESPONSE


class MockLLMResponse:
    """模拟 LLM 响应对象。"""

    def __init__(self, scenario: dict):
        self.scenario = scenario
        # 模拟 Token 用量
        self.usage = {"input_tokens": 100, "output_tokens": 50}
        self.input_tokens = 100
        self.output_tokens = 50

    @property
    def type(self) -> str:
        return self.scenario["type"]

    @property
    def content(self) -> str:
        if self.type == "text":
            return self.scenario.get("content", "")
        return ""

    @property
    def tool_calls(self) -> list:
        """返回工具调用列表。"""
        if self.type != "tool_call":
            return []
        return [{
            "id": "mock_tool_call_001",
            "name": self.scenario["tool_name"],
            "input": self.scenario["tool_args"],
        }]

    @property
    def stop_reason(self) -> str:
        if self.type == "tool_call":
            return "tool_use"
        return "end_turn"


class MockLLMClient:
    """
    Mock LLM 客户端，替换真实 LLM Client。
    """

    def __init__(self, *args, **kwargs):
        self.call_count = 0
        self.last_messages = []

    def _extract_user_message(self, messages: list) -> str:
        """从消息列表中提取最后一条用户消息内容。"""
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "user":
                content = msg.get("content", "")
                if isinstance(content, str):
                    return content
                elif isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            return block.get("text", "")
        return ""

    def complete(self, messages: list, tools: list = None, **kwargs) -> MockLLMResponse:
        """同步完成接口。"""
        self.call_count += 1
        self.last_messages = messages
        user_message = self._extract_user_message(messages)
        return MockLLMResponse(match_scenario(user_message))

    async def async_complete(self, messages: list, tools: list = None, **kwargs) -> MockLLMResponse:
        """异步完成接口。"""
        return self.complete(messages, tools, **kwargs)

    async def stream_complete(self, messages: list, **kwargs):
        """流式完成接口，模拟 SSE 流式输出。"""
        response = self.complete(messages, **kwargs)
        if response.type == "text":
            for char in response.content:
                yield {"type": "text_delta", "delta": char}
        yield {"type": "message_stop"}

    # 兼容 anthropic/openai 风格接口
    def create(self, *args, **kwargs):
        messages = kwargs.get("messages", [])
        return self.complete(messages)
