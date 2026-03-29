"""
acp_protocol.py — ACP（Agent Communication Protocol）跨进程协议

设计目标：
  两个独立运行的 my_openclaw 实例通过 HTTP 互联，
  主 agent 发 spawn 请求，工作 agent 执行完任务后把结果 POST 回来。
"""

import asyncio  # 异步事件循环支持，用于创建 Future 和协程
import logging  # 日志记录模块，用于输出 ACP 协议运行日志
import uuid     # 生成唯一标识符，用于 session_id 和 request_id
from dataclasses import dataclass, field  # 数据类装饰器，简化消息结构定义
from typing import Optional  # 可选类型注解，用于 callback_url 等可选字段

import httpx  # 异步 HTTP 客户端，用于发送 ACP 请求（比 aiohttp 更轻量）

logger = logging.getLogger(__name__)  # 获取模块级 logger，用于输出协议日志

# ACP 协议版本，发送请求时附带，接收方可做版本兼容检查
ACP_VERSION = "1.0"


@dataclass
class ACPMessage:
    """
    ACP 消息结构。

    type 字段决定消息含义：
      spawn  → 主 agent 请求工作 agent 执行任务
      reply  → 工作 agent 把结果推回主 agent
      abort  → 主 agent 取消正在执行的任务
    """
    type: str              # "spawn" / "reply" / "abort"
    session_id: str        # 工作 agent 侧的 session ID（spawn 时由主 agent 生成）
    payload: dict          # 消息内容（spawn: {"prompt": "..."}, reply: {"result": "..."}）
    callback_url: Optional[str] = None   # 工作 agent 完成后把结果 POST 到这个 URL
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))  # 请求唯一 ID，默认自动生成 UUID
    version: str = ACP_VERSION  # 协议版本号，默认使用全局 ACP_VERSION


# 跨进程任务的等待槽：request_id → asyncio.Future
# 主 agent 发出 spawn 后，把 Future 放这里，工作 agent 回调时 set_result
_pending_acp_tasks: dict[str, asyncio.Future] = {}


def register_pending_acp_task(request_id: str) -> asyncio.Future:
    """
    注册一个等待中的 ACP 任务 Future。
    主 agent 发出 spawn 请求后调用，等待工作 agent 的 reply 回调。
    """
    loop = asyncio.get_event_loop()  # 获取当前事件循环，用于创建 Future
    future: asyncio.Future = loop.create_future()   # 创建 Future，等待 reply 时 set_result
    _pending_acp_tasks[request_id] = future  # 将 Future 存入等待槽，key 为 request_id
    logger.debug(f"[acp] 注册等待任务: request_id={request_id}")  # 调试日志，记录任务注册
    return future  # 返回 Future，供调用方 await 等待结果


def resolve_pending_acp_task(request_id: str, result: str) -> bool:
    """
    收到 reply 消息时，把结果设置到对应的 Future。
    返回 True 表示成功找到并 resolve 了 Future。
    """
    future = _pending_acp_tasks.pop(request_id, None)  # 从等待槽中取出并移除 Future
    if future and not future.done():  # 检查 Future 存在且未完成（避免重复设置）
        future.set_result(result)   # 唤醒等待这个 request_id 的协程，设置结果
        logger.debug(f"[acp] resolve Future: request_id={request_id}")  # 调试日志，记录任务完成
        return True  # 返回 True 表示成功 resolve
    logger.warning(f"[acp] 未找到等待任务或已完成: request_id={request_id}")  # 警告日志，任务未找到或已完成
    return False  # 返回 False 表示未找到或无法 resolve


async def send_acp_message(
    target_url: str,
    msg: ACPMessage,
    timeout: float = 30.0,
) -> dict:
    """
    向目标 agent 发送 ACP 消息（HTTP POST）。

    参数：
      target_url: 目标 agent 的 ACP 端点（如 http://localhost:8081/acp）
      msg: 要发送的 ACP 消息
      timeout: 请求超时秒数

    返回：
      目标 agent 的响应 JSON（通常是 {"status": "accepted", "session_id": "..."}）
    """
    payload = {  # 构造 HTTP 请求体，将 ACPMessage 转为可序列化的字典
        "type": msg.type,              # 消息类型
        "session_id": msg.session_id,  # Session ID
        "payload": msg.payload,        # 消息内容
        "callback_url": msg.callback_url,  # 回调 URL
        "request_id": msg.request_id,  # 请求唯一 ID
        "version": msg.version,        # 协议版本
    }
    logger.info(f"[acp] 发送消息: type={msg.type}, target={target_url}, request_id={msg.request_id}")  # 信息日志，记录发送

    async with httpx.AsyncClient(timeout=timeout) as client:  # 创建异步 HTTP 客户端，设置超时
        # 使用 httpx 异步 POST，避免阻塞事件循环
        response = await client.post(target_url, json=payload)  # 发送 POST 请求，payload 自动转为 JSON
        response.raise_for_status()   # 非 2xx 状态码抛出异常，由调用方捕获处理
        return response.json()  # 解析并返回响应 JSON


async def receive_acp_message(msg: dict, local_callback_url: str) -> dict:
    """
    处理入站 ACP 消息（由 /acp 路由调用）。

    根据消息 type 分发处理：
      spawn  → 新建 session，执行任务，完成后 POST reply 到 callback_url
      reply  → resolve 对应的等待 Future
      abort  → 取消正在执行的任务
    """
    msg_type = msg.get("type")  # 获取消息类型
    request_id = msg.get("request_id", "")  # 获取请求 ID，不存在时默认为空字符串
    session_id = msg.get("session_id", str(uuid.uuid4()))  # 获取 session ID，没有时生成新的
    payload = msg.get("payload", {})  # 获取消息内容，默认为空字典
    callback_url = msg.get("callback_url")  # 获取回调 URL

    logger.info(f"[acp] 收到消息: type={msg_type}, request_id={request_id}")  # 信息日志，记录接收

    if msg_type == "spawn":  # 处理 spawn 消息：工作 agent 收到任务请求
        # 工作 agent 收到任务请求：在后台执行，完成后回调
        task_prompt = payload.get("prompt", "")  # 从 payload 中提取任务提示词
        if not task_prompt:  # 检查任务提示词是否为空
            return {"status": "error", "reason": "payload.prompt 为空"}  # 返回错误，提示词不能为空

        # 异步执行任务，不阻塞当前请求（create_task 立即返回，任务在后台运行）
        asyncio.create_task(
            _execute_acp_task(
                session_id=session_id,      # 传递 session ID
                prompt=task_prompt,         # 传递任务提示词
                callback_url=callback_url,  # 传递回调 URL
                request_id=request_id,      # 传递请求 ID
            )
        )
        return {"status": "accepted", "session_id": session_id}  # 立即返回已接受状态

    elif msg_type == "reply":  # 处理 reply 消息：主 agent 收到工作 agent 的结果回调
        # 主 agent 收到工作 agent 的结果回调：resolve 等待的 Future
        result_text = payload.get("result", "")  # 从 payload 中提取结果文本
        resolved = resolve_pending_acp_task(request_id, result_text)  # 尝试 resolve 对应的 Future
        return {"status": "ok" if resolved else "not_found"}  # 返回处理状态

    elif msg_type == "abort":  # 处理 abort 消息：取消正在执行的任务
        # 取消任务（简化实现：记录日志，实际中断由 session 的 interrupt 机制处理）
        logger.info(f"[acp] 收到 abort 请求: request_id={request_id}, session={session_id}")  # 记录取消请求
        return {"status": "ok"}  # 返回成功（简化实现，实际中断由其他机制处理）

    else:  # 未知消息类型
        logger.warning(f"[acp] 未知消息类型: {msg_type}")  # 警告日志，记录未知类型
        return {"status": "error", "reason": f"未知 type: {msg_type}"}  # 返回错误，未知类型


# 全局变量，存储 agent 实例引用（由 server.py 在初始化时设置）
_acp_agent_instance = None  # Agent 实例引用，通过 set_acp_agent() 设置


def set_acp_agent(agent) -> None:
    """
    设置 ACP 协议使用的 Agent 实例。
    由 server.py 在初始化时调用，解决循环依赖问题。
    """
    global _acp_agent_instance  # 声明使用全局变量
    _acp_agent_instance = agent  # 保存 agent 实例引用
    logger.debug(f"[acp] Agent 实例已设置: {agent}")  # 调试日志，记录设置完成


async def _execute_acp_task(
    session_id: str,
    prompt: str,
    callback_url: Optional[str],
    request_id: str,
) -> None:
    """
    在工作 agent 侧执行 ACP 任务，完成后把结果 POST 回主 agent。
    """
    try:
        # 获取 agent 实例
        agent = _acp_agent_instance  # 从全局变量获取 agent 实例
        if agent is None:  # 检查 agent 是否已设置
            raise RuntimeError("ACP Agent 实例未设置，请确保 server.py 已调用 set_acp_agent()")  # 抛出异常

        result_parts = []  # 收集结果片段的列表
        # 调用 agent.run_turn() 执行单轮对话，流式获取结果
        async for event in agent.run_turn(session_id=session_id, user_message=prompt):
            if event.get("type") == "text_delta":  # 如果是文本增量事件
                result_parts.append(event.get("content", ""))  # 追加内容到结果列表

        result_text = "".join(result_parts).strip()  # 合并所有片段，去除首尾空白
        logger.info(f"[acp] 任务完成: session={session_id}, 结果长度={len(result_text)}")  # 记录任务完成

        # 把结果 POST 回主 agent（如果有 callback_url）
        if callback_url:
            reply_msg = ACPMessage(
                type="reply",               # 消息类型为 reply
                session_id=session_id,      # 相同的 session ID
                payload={"result": result_text},  # 结果文本放入 payload
                request_id=request_id,      # 相同的 request ID，用于匹配
            )
            await send_acp_message(callback_url, reply_msg)  # 发送 reply 消息

    except Exception as e:  # 捕获所有异常，确保即使失败也要回调
        logger.error(f"[acp] 任务执行失败: session={session_id}, error={e}")  # 错误日志，记录异常
        if callback_url:
            # 失败也要回调，告知主 agent 任务出错
            error_msg = ACPMessage(
                type="reply",               # 消息类型仍为 reply
                session_id=session_id,      # 相同的 session ID
                payload={"result": f"任务执行失败: {e}", "error": True},  # 错误信息放入 payload
                request_id=request_id,      # 相同的 request ID
            )
            try:
                await send_acp_message(callback_url, error_msg)  # 尝试发送错误回调
            except Exception as cb_err:
                logger.error(f"[acp] 错误回调也失败: {cb_err}")  # 记录回调失败
