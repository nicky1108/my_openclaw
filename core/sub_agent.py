"""
core/sub_agent.py — 子代理运行时（Upgrade 21）

SubAgentRunner 是一个轻量级子代理：
  - 有独立的对话历史（不共享主 Agent 的 messages）
  - 可以有专属的 system_prompt（实现"专家角色"）
  - 共享主 Agent 的工具注册表（通过 allowed_tools 白名单限制权限）
  - 单次运行，任务完成即销毁（不持久化）

设计原则：
  子代理是"临时雇来的专家"，做完事就走，不留痕迹（不写入会话历史）。
  它和主代理共享工具，但只被允许使用白名单里的工具（细粒度权限控制）。
"""

import asyncio
import logging
import uuid
from typing import Any

logger = logging.getLogger(__name__)

# 最大 spawn 嵌套深度（防止无限递归：主 → 子 → 孙 → 曾孙...）
MAX_SPAWN_DEPTH = 3

# 上下文变量：当前 spawn 嵌套深度（每个异步任务独立，不互相干扰）
import contextvars
_current_spawn_depth: contextvars.ContextVar[int] = contextvars.ContextVar(
    "spawn_depth", default=0
)


class SubAgentRunner:
    """
    轻量级子代理运行时。

    生命周期：spawn_agent 工具调用时创建 → run() 运行任务 → 返回结果 → 销毁。
    """

    def __init__(
        self,
        task: str,
        system_prompt: str = "",
        max_turns: int = 10,
        allowed_tools: list[str] | None = None,  # None 表示继承主代理的全部工具
        llm_client=None,                          # LLM 客户端（由调用方注入）
        tool_registry=None,                       # 工具注册表（由调用方注入）
    ):
        # 子任务描述，作为第一条用户消息
        self.task = task
        # 专属 system_prompt（空字符串表示使用默认）
        self.system_prompt = system_prompt
        # 最大运行轮次（防止子代理死循环）
        self.max_turns = max(1, min(max_turns, 20))   # 限制在 1~20 之间
        # 工具白名单（None 表示全部可用）
        self.allowed_tools = set(allowed_tools) if allowed_tools else None
        # LLM 客户端（调用 LLM 生成回复）
        self._llm = llm_client
        # 工具注册表（执行工具调用）
        self._tool_registry = tool_registry
        # 子代理唯一 ID（用于日志追踪）
        self._agent_id = f"sub_{uuid.uuid4().hex[:8]}"
        # 独立的对话历史（不共享主代理）
        self._messages: list[dict] = []

    async def run(self) -> str:
        """
        运行子代理，执行 task，返回最终结果字符串。

        流程：
        1. 把 task 作为第一条用户消息
        2. 调用 LLM → 如果有工具调用，执行工具 → 把结果给 LLM → 循环
        3. LLM 不再调用工具（纯文字回复）→ 返回这条回复作为结果
        4. 超过 max_turns → 强制返回提示
        """
        logger.info(f"[sub_agent:{self._agent_id}] 开始运行，任务：{self.task[:80]}...")

        # 构建子代理的 system_prompt（如果未指定，使用默认）
        if not self.system_prompt:
            self.system_prompt = "你是一个 AI 助手，请完成交给你的任务。"

        # 初始化对话历史：第一条是 system 消息，然后是用户消息（任务描述）
        # LLMClient.chat() 不接受 system_prompt 参数，需要通过 messages 传入
        self._messages = [
            {"role": "system", "content": self.system_prompt},  # system prompt 作为第一条消息
            {"role": "user", "content": self.task},             # 用户任务作为第二条消息
        ]

        # 获取可用的工具 schema（根据白名单过滤）
        all_schemas = self._tool_registry.get_all_schemas() if self._tool_registry else []
        if self.allowed_tools is not None:
            # 只保留白名单里的工具
            tools_for_llm = [s for s in all_schemas if s.get("name") in self.allowed_tools]
        else:
            tools_for_llm = all_schemas   # 全部工具

        # ── Agent 运行循环 ────────────────────────────────────────────────────
        for turn in range(self.max_turns):
            logger.debug(f"[sub_agent:{self._agent_id}] 第 {turn + 1} 轮")

            try:
                # 调用 LLM（非流式，等待完整响应）
                # 注意：LLMClient.chat() 签名是 chat(messages, tools=None)，不接受 system_prompt
                response = await self._llm.chat(
                    messages=self._messages,
                    tools=tools_for_llm if tools_for_llm else None,
                )
            except Exception as e:
                logger.error(f"[sub_agent:{self._agent_id}] LLM 调用失败：{e}", exc_info=True)
                return f"[子代理 {self._agent_id}] LLM 调用失败：{e}"

            # 解析 LLM 响应
            content = response.get("content", "")      # 文字回复
            tool_calls = response.get("tool_calls", []) # 工具调用列表

            # 把 LLM 的回复加入对话历史
            self._messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})

            if not tool_calls:
                # LLM 没有调用工具 → 任务完成，返回文字回复
                logger.info(
                    f"[sub_agent:{self._agent_id}] 完成（{turn + 1} 轮），"
                    f"结果长度：{len(content)} 字符"
                )
                return self._format_result(content, turn + 1, success=True)

            # LLM 调用了工具 → 执行工具，把结果加入对话历史
            tool_results = await self._execute_tools(tool_calls)
            # 把工具结果作为 tool 角色消息加入历史
            for tc, tr in zip(tool_calls, tool_results):
                self._messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", ""),
                    "content": tr,
                })

        # 达到最大轮次，强制返回
        logger.warning(
            f"[sub_agent:{self._agent_id}] 达到最大轮次 {self.max_turns}，强制返回"
        )
        # 取最后一条助手消息作为「目前的进展」
        last_content = next(
            (m["content"] for m in reversed(self._messages) if m["role"] == "assistant" and m.get("content")),
            "（无有效回复）"
        )
        return self._format_result(
            f"[注意：已达到最大执行轮次 {self.max_turns}，以下是目前的进展]\n\n{last_content}",
            self.max_turns,
            success=False,
        )

    async def _execute_tools(self, tool_calls: list[dict]) -> list[str]:
        """
        执行子代理的工具调用（复用 Upgrade 18 的并发逻辑，或串行也可以）。
        返回与 tool_calls 等长的结果列表。
        """
        results = []
        for tc in tool_calls:
            tool_name = tc.get("name", "")
            args = tc.get("arguments", {}) if isinstance(tc.get("arguments"), dict) else {}

            # 检查工具是否在白名单里（allowed_tools=None 表示全部允许）
            if self.allowed_tools is not None and tool_name not in self.allowed_tools:
                results.append(f"[{tool_name}] 子代理无权限使用此工具（不在 allowed_tools 列表中）")
                continue

            # 防止子代理递归调用 spawn_agent 超过深度限制
            if tool_name in ("spawn_agent", "spawn_agents_parallel"):
                current_depth = _current_spawn_depth.get(0)
                if current_depth >= MAX_SPAWN_DEPTH:
                    results.append(
                        f"[{tool_name}] 已达到最大子代理嵌套深度（{MAX_SPAWN_DEPTH}），"
                        "禁止继续递归 spawn。请直接完成当前任务。"
                    )
                    continue

            # 执行工具
            try:
                result = await self._tool_registry.execute(tool_name, args)
                results.append(result)
            except Exception as e:
                logger.error(f"[sub_agent:{self._agent_id}] 工具 {tool_name!r} 执行失败：{e}")
                results.append(f"[{tool_name}] 执行失败：{e}")

        return results

    def _format_result(self, content: str, turns: int, success: bool) -> str:
        """
        格式化子代理的最终返回结果，让主代理能清楚识别。
        """
        status = "成功" if success else "已达最大轮次"
        return (
            f"[子代理结果] agent_id={self._agent_id}，状态={status}（共 {turns} 轮）\n"
            f"任务：{self.task[:100]}{'...' if len(self.task) > 100 else ''}\n"
            f"结果：\n{content}"
        )
