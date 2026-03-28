"""
core/llm_client.py — 大模型客户端
职责：封装与 LLM 服务的通信细节，向上层暴露简洁的 chat 接口
"""

from openai import OpenAI  # 导入同步客户端类，用于向兼容格式的大模型 API 发送请求


class LLMClient:
    """大模型客户端，封装与 LLM 服务的通信逻辑"""

    def __init__(
        self,
        api_key: str = "",             # 鉴权密钥，由各 LLM 服务商提供，默认空字符串（可从环境变量读取）
        base_url: str | None = None,   # LLM 服务地址，None 时使用默认地址；换服务商改这里
        model: str = "",               # 模型名称，不同服务商有不同的模型标识符，默认空字符串（可从环境变量读取）
    ):
        # 如果没有传入 api_key，尝试从环境变量读取
        if not api_key:
            import os  # os 模块用于读取环境变量
            api_key = os.environ.get("OPENAI_API_KEY", "")

        # 如果没有传入 base_url，尝试从环境变量读取
        if base_url is None:
            import os  # os 模块用于读取环境变量
            base_url = os.environ.get("OPENAI_BASE_URL", None)

        # 如果没有传入 model，尝试从环境变量读取
        if not model:
            import os  # os 模块用于读取环境变量
            model = os.environ.get("OPENAI_MODEL", "MiniMax-Text-01")

        # 保存模型名称为实例变量，chat() 方法发请求时需要用到
        self.model = model

        # 保存服务地址为实例变量，方便外部查看当前连接的是哪个 LLM 服务
        self.base_url = base_url

        # 创建同步客户端实例，传入密钥和服务地址
        # base_url 为 None 时，客户端会使用内置默认地址
        self._client = OpenAI(
            api_key=api_key,    # 鉴权密钥，每次请求都会带在请求头里
            base_url=base_url,  # 大模型 API 的服务地址，支持任意兼容格式的服务商
        )

    def chat(self, messages: list[dict]) -> str:
        """
        向大模型发送对话消息列表，等待并返回回复的文字内容。

        参数：
            messages: 消息列表，每条消息是 {"role": "...", "content": "..."} 格式的字典

        返回：
            LLM 服务回复的纯文字字符串
        """
        # 调用大模型 API 的 chat completions 接口，发起同步请求并等待响应
        response = self._client.chat.completions.create(
            model=self.model,      # 指定使用的模型名称
            messages=messages,     # 传入完整的对话消息列表
        )

        # 从响应结构中取出第一个候选结果的消息内容并返回
        # choices[0] 是置信度最高的回复；message.content 是回复的纯文字
        return response.choices[0].message.content
