"""
acp_tools.py — ACP 跨进程工具

提供两个工具给 agent 使用：
  acp_send  → 向远端 agent 发送任务，等待结果
  acp_abort → 取消远端 agent 正在执行的任务
"""

import asyncio  # 异步支持，用于等待 Future 和超时处理
import logging  # 日志记录模块
import uuid     # 生成唯一标识符
from typing import Optional  # 可选类型注解

logger = logging.getLogger(__name__)  # 获取模块级 logger

# 工具名 → 处理函数的映射（SkillLoader 格式）
# 这个字典会被 server.py 导入并注册到 ToolRegistry
SKILL_HANDLERS = {}  # 在文件末尾填充

# 工具的 JSON Schema 定义（供 LLM function calling 使用）
# 这个列表会被 server.py 导入用于注册工具 schema
SKILL_TOOL_SCHEMAS = []  # 在文件末尾填充


async def _handle_acp_send(args: dict, config: dict) -> str:
    """
    向远端 agent 发送任务，等待结果。

    工作流程：
    1. 生成 session_id 和 request_id
    2. 注册等待 Future
    3. 发送 spawn 消息给远端 agent
    4. 等待远端 reply 回调（通过 Future）
    5. 返回结果给 LLM
    """
    # 延迟导入避免循环依赖
    from core.acp_protocol import (
        ACPMessage, send_acp_message, register_pending_acp_task
    )

    target_url = args.get("target_url", "").strip()  # 获取目标 URL，去除首尾空白
    task_prompt = args.get("task_prompt", "").strip()  # 获取任务提示词，去除首尾空白
    timeout = float(args.get("timeout", 120))  # 获取超时时间，默认 120 秒，转为浮点数

    if not target_url:  # 检查目标 URL 是否为空
        return "错误：target_url 不能为空"  # 返回错误信息
    if not task_prompt:  # 检查任务提示词是否为空
        return "错误：task_prompt 不能为空"  # 返回错误信息

    # 生成本次 ACP 任务的唯一标识
    session_id = str(uuid.uuid4())  # 生成新的 session ID（UUID 格式）
    request_id = str(uuid.uuid4())  # 生成新的 request ID（UUID 格式）

    # 计算本地的 callback URL（远端完成后 POST 到这里）
    local_port = config.get("port", 8080)  # 从配置中获取本地端口，默认 8080
    callback_url = f"http://localhost:{local_port}/acp"  # 构造回调 URL，工作 agent 把结果 POST 回本机

    # 注册等待 Future（远端回调时 resolve）
    future = register_pending_acp_task(request_id)  # 注册等待任务，返回 Future

    # 构造 spawn 消息
    spawn_msg = ACPMessage(
        type="spawn",               # 消息类型为 spawn（请求执行任务）
        session_id=session_id,      # 使用生成的 session ID
        payload={"prompt": task_prompt},  # 任务提示词放入 payload
        callback_url=callback_url,  # 设置回调 URL
        request_id=request_id,      # 使用生成的 request ID
    )

    try:
        # 发送任务给远端 agent
        resp = await send_acp_message(target_url, spawn_msg)  # 异步发送消息
        if resp.get("status") != "accepted":  # 检查远端是否接受任务
            return f"远端 agent 拒绝任务: {resp}"  # 返回拒绝信息

        logger.info(f"[acp_send] 任务已发送，等待结果, request_id={request_id}, timeout={timeout}s")  # 记录日志

        # 等待远端 reply 回调（超时后抛 asyncio.TimeoutError）
        result = await asyncio.wait_for(future, timeout=timeout)  # 等待 Future 完成，带超时
        return f"远端任务完成（session: {session_id}）：\n{result}"  # 返回成功结果

    except asyncio.TimeoutError:  # 捕获超时异常
        return f"远端任务超时（{timeout}s），session_id={session_id}，可用 acp_abort 取消"  # 返回超时信息
    except Exception as e:  # 捕获其他所有异常
        return f"ACP 任务失败: {e}"  # 返回错误信息


async def _handle_acp_abort(args: dict, config: dict) -> str:
    """向远端 agent 发送 abort 消息，取消正在执行的任务"""
    # 延迟导入避免循环依赖
    from core.acp_protocol import ACPMessage, send_acp_message

    target_url = args.get("target_url", "").strip()  # 获取目标 URL
    session_id = args.get("session_id", "").strip()  # 获取 session ID
    request_id = args.get("request_id", "").strip()  # 获取 request ID

    if not target_url or not session_id:  # 检查必需参数
        return "错误：target_url 和 session_id 不能为空"  # 返回错误信息

    # 构造 abort 消息
    abort_msg = ACPMessage(
        type="abort",               # 消息类型为 abort（取消任务）
        session_id=session_id,      # 要取消的任务的 session ID
        payload={},                 # abort 消息不需要 payload
        request_id=request_id or str(uuid.uuid4()),  # 使用提供的 request_id 或生成新的
    )

    try:
        resp = await send_acp_message(target_url, abort_msg)  # 异步发送 abort 消息
        return f"已发送取消请求: {resp}"  # 返回成功信息
    except Exception as e:  # 捕获所有异常
        return f"发送取消请求失败: {e}"  # 返回错误信息


# 填充工具处理器映射（在模块加载时执行）
# 这个字典会被 server.py 导入用于注册工具
SKILL_HANDLERS = {
    "acp_send": _handle_acp_send,    # acp_send 工具映射到 _handle_acp_send 函数
    "acp_abort": _handle_acp_abort,  # acp_abort 工具映射到 _handle_acp_abort 函数
}

# 填充工具 Schema 列表（在模块加载时执行）
# 这个列表会被 server.py 导入用于注册工具 schema
SKILL_TOOL_SCHEMAS = [
    {
        "type": "function",  # 工具类型为 function
        "function": {
            "name": "acp_send",  # 工具名称
            "description": "向远端 my_openclaw 实例发送任务，等待执行结果后返回。用于将子任务分发到其他 agent 执行，实现分布式任务处理。",  # 工具描述
            "parameters": {  # 参数定义
                "type": "object",  # 参数类型为对象
                "properties": {  # 参数属性
                    "target_url": {  # target_url 参数
                        "type": "string",  # 字符串类型
                        "description": "目标 agent 的 ACP 端点 URL，如 http://192.168.1.2:8081/acp",  # 参数描述
                    },
                    "task_prompt": {  # task_prompt 参数
                        "type": "string",  # 字符串类型
                        "description": "要让远端 agent 执行的任务说明，用自然语言描述任务内容",  # 参数描述
                    },
                    "timeout": {  # timeout 参数
                        "type": "number",  # 数字类型
                        "description": "等待超时秒数，默认 120 秒",  # 参数描述
                        "default": 120,  # 默认值
                    },
                },
                "required": ["target_url", "task_prompt"],  # 必填参数列表
            },
        },
    },
    {
        "type": "function",  # 工具类型为 function
        "function": {
            "name": "acp_abort",  # 工具名称
            "description": "取消远端 agent 正在执行的 ACP 任务。当任务执行时间过长或需要中断时使用。",  # 工具描述
            "parameters": {  # 参数定义
                "type": "object",  # 参数类型为对象
                "properties": {  # 参数属性
                    "target_url": {  # target_url 参数
                        "type": "string",  # 字符串类型
                        "description": "目标 agent 的 ACP 端点 URL",  # 参数描述
                    },
                    "session_id": {  # session_id 参数
                        "type": "string",  # 字符串类型
                        "description": "要取消的任务的 session ID（由 acp_send 返回）",  # 参数描述
                    },
                    "request_id": {  # request_id 参数
                        "type": "string",  # 字符串类型
                        "description": "要取消的任务的 request ID（可选，用于精确匹配）",  # 参数描述
                    },
                },
                "required": ["target_url", "session_id"],  # 必填参数列表
            },
        },
    },
]
