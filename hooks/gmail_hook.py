# hooks/gmail_hook.py
# Gmail Hook：轮询新邮件，匹配过滤规则，触发 Agent
# Step 70 新增：基于 Gmail History API 的轻量轮询器，避免低效全量扫描
#
# 工作流程：
#   1. 启动时获取当前 historyId 作为基准（不处理历史邮件，防止批量触发）
#   2. 每 poll_interval 秒调用 Gmail History API 获取增量变更
#   3. 提取新增消息 ID → 拉取完整邮件内容 → 匹配过滤规则 → 构建 prompt → 触发 Agent

import asyncio                       # 异步事件循环，用于后台轮询循环和 sleep
import aiohttp                       # 异步 HTTP 客户端，用于调用 Gmail REST API
import logging                       # 日志模块，记录轮询状态和触发事件
import base64                        # Base64 解码，Gmail API 返回的邮件正文是 urlsafe base64 编码
from typing import Callable, Optional, List  # 类型注解

logger = logging.getLogger(__name__)  # 本模块专属 logger

# Gmail REST API 基础 URL（v1），所有请求都以此为前缀
# 使用 /users/me 表示操作当前授权用户的邮箱（无需硬编码邮箱地址）
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

# 单封邮件正文最大字符数，防止超长邮件耗尽 LLM context window
MAX_BODY_CHARS = 3000


def _parse_email_message(msg_data: dict) -> dict:
    """
    解析 Gmail API 返回的 message 对象，提取关键字段。
    
    Gmail API 返回的 message 结构较复杂（嵌套 payload/parts/headers），
    此函数做扁平化处理，返回 Agent prompt 易于使用的字典格式。
    
    参数：
        msg_data: Gmail API /messages/{id}?format=full 返回的原始 dict
    
    返回：
        {id, thread_id, from, to, subject, date, body}
    """
    # 把 headers 数组转为 key→value 字典，便于按名称查找
    # Gmail 头部名称不区分大小写（RFC 2822），统一转为小写
    headers = {}
    for h in msg_data.get("payload", {}).get("headers", []):
        headers[h["name"].lower()] = h["value"]  # 转小写键，规避大小写不一致问题

    # 递归提取邮件正文（优先 text/plain，因为 LLM 处理纯文本比 HTML 更高效）
    body = ""  # 初始化正文为空，extract_body 成功后会更新

    def extract_body(part: dict) -> bool:
        """
        递归遍历 MIME 树，找到第一个 text/plain 部分并解码。
        
        Gmail 的 MIME 结构可能是：
          - 单一 text/plain（简单邮件）
          - multipart/alternative 包含 text/plain + text/html（常见格式）
          - multipart/mixed 包含正文 + 附件（带附件的邮件）
        
        返回 True 表示已找到正文，停止递归（避免重复读取）
        """
        nonlocal body  # 引用外层的 body 变量，递归找到时写入

        if part.get("mimeType") == "text/plain":
            # 找到纯文本部分，提取 base64 编码的 data
            data = part.get("body", {}).get("data", "")
            if data:
                # Gmail 使用 URL-safe Base64 编码，末尾可能缺 padding（"=="）
                # 加上 "==" 补全 padding 再解码，errors="ignore" 跳过非法字节
                body = base64.urlsafe_b64decode(
                    data + "=="
                ).decode("utf-8", errors="ignore")
                return True  # 已找到正文，返回 True 停止递归

        # 当前 part 不是 text/plain，递归遍历子 parts（处理 multipart）
        for sub in part.get("parts", []):
            if extract_body(sub):
                return True  # 子树找到了，提前结束

        return False  # 当前分支未找到 text/plain

    # 从顶层 payload 开始递归提取
    extract_body(msg_data.get("payload", {}))

    return {
        "id":        msg_data.get("id", ""),             # Gmail 消息唯一 ID
        "thread_id": msg_data.get("threadId", ""),        # 会话线程 ID（同一主题的往来邮件）
        "from":      headers.get("from", ""),             # 发件人（含姓名和地址）
        "to":        headers.get("to", ""),               # 收件人
        "subject":   headers.get("subject", "（无主题）"), # 主题，Gmail 空主题不显示
        "date":      headers.get("date", ""),             # 发送时间（RFC 2822 格式）
        "body":      body[:MAX_BODY_CHARS],               # 正文截断，防止 LLM context 溢出
    }


class GmailWatcher:
    """
    Gmail 轮询器：定期检查新邮件，匹配过滤规则后触发 Agent。
    
    使用 Gmail History API 而非 messages.list：
    - History API 基于增量 historyId，只返回上次检查后的变化，效率更高
    - messages.list 每次全量返回，处理量随邮箱邮件数增长，不适合高频轮询
    
    线程安全：基于 asyncio 单线程，无需加锁。
    """

    def __init__(self, config: dict, trigger_agent: Callable):
        """
        初始化 GmailWatcher。
        
        参数：
            config:        config.json 中 gmail_hook 配置块的字典
            trigger_agent: async 回调函数，签名为 (prompt: str, context: dict) -> None
                           由 server.py 传入，负责将 prompt 注入 Agent 执行
        """
        self.config = config                                # 保存完整配置，供各方法读取
        self.trigger_agent = trigger_agent                  # 触发 Agent 的回调（由 server.py 注入）
        # 轮询间隔（秒），默认 60s；太短会消耗 Gmail API 配额，太长响应不及时
        self.poll_interval = config.get("poll_interval_seconds", 60)
        # 上次已处理的 historyId（History API 的游标），None 表示尚未初始化
        self._last_history_id: Optional[str] = None
        # 运行标志，stop() 时置 False 让后台循环自然退出
        self._running = False

    async def start(self) -> None:
        """
        启动 Gmail 轮询后台循环。
        
        先检查 enabled 标志，disabled 时静默返回，不影响整体启动流程。
        获取初始 historyId 作为基准，避免把历史邮件当做新邮件处理。
        """
        # enabled: false 时直接返回，不启动任何后台任务
        if not self.config.get("enabled", False):
            logger.debug("[Gmail] gmail_hook.enabled=false，不启动 GmailWatcher")
            return

        logger.info(f"[Gmail] 启动 Gmail 监听（轮询间隔 {self.poll_interval}s）")
        self._running = True  # 设置运行标志，让 _loop 进入循环

        # 获取初始 historyId（当前邮箱状态的快照）
        # 只处理此 historyId 之后到达的新邮件，避免服务重启时重复处理历史邮件
        try:
            self._last_history_id = await self._get_history_id()
            logger.info(f"[Gmail] 初始化 historyId={self._last_history_id}")
        except Exception as e:
            # 初始化失败（如网络不可用、token 失效），记录错误并退出
            # 不应影响整个服务启动，所以只 log 不 raise
            logger.error(f"[Gmail] 初始化失败，GmailWatcher 未启动: {e}")
            self._running = False
            return

        # 进入轮询主循环（后台运行，通过 asyncio.create_task 调用此方法）
        await self._loop()

    def stop(self) -> None:
        """
        停止轮询循环。
        
        置 _running = False 后，下一次 asyncio.sleep 结束时循环会自然退出。
        不需要强制取消 task，因为 sleep 超时后会检查标志。
        """
        self._running = False
        logger.info("[Gmail] GmailWatcher 已停止")

    async def _loop(self) -> None:
        """
        轮询主循环：等待 poll_interval 秒后检查新邮件，循环往复。
        
        先 sleep 再检查（而非先检查再 sleep），原因：
        - 启动时已记录了当前 historyId，立即检查不会有新邮件
        - 先 sleep 避免启动瞬间的无效 API 调用
        """
        while self._running:
            try:
                # 等待一个完整的轮询周期再检查（避免启动时立即调用 API）
                await asyncio.sleep(self.poll_interval)

                # 检查 stop() 是否在 sleep 期间被调用
                if not self._running:
                    break

                # 执行一次新邮件检查
                await self._check_new_emails()

            except asyncio.CancelledError:
                # task 被 cancel（服务关闭），正常退出
                break
            except Exception as e:
                # 单次轮询失败不应停止整个监听，记录日志后继续下一轮
                logger.error(f"[Gmail] 轮询出错: {e}", exc_info=True)

    async def _get_history_id(self) -> str:
        """
        获取当前邮箱的 historyId（通过 Gmail profile 接口）。
        
        historyId 是 Gmail 的单调递增游标，每次邮箱状态变化时递增。
        History API 的 startHistoryId 参数就是基于此值做增量查询。
        
        返回：
            str — 当前 historyId 字符串（History API 需要字符串类型）
        """
        from hooks.gmail_auth import get_access_token  # 延迟导入，避免循环依赖

        token = await get_access_token()  # 获取当前有效的 access_token

        # 调用 Gmail profile 接口，返回当前用户的邮箱信息（含 historyId）
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{GMAIL_API_BASE}/profile",
                headers={"Authorization": f"Bearer {token}"},  # Bearer token 认证
                timeout=aiohttp.ClientTimeout(total=10),         # 超时 10 秒，防止 hang 住
            ) as resp:
                resp.raise_for_status()      # 非 2xx 状态码抛出异常
                data = await resp.json()     # 解析 JSON 响应
                return str(data.get("historyId", "1"))  # 转 str，防止类型不一致

    async def _check_new_emails(self) -> None:
        """
        检查 _last_history_id 之后的新邮件（增量查询）。
        
        使用 Gmail History API（/history?startHistoryId=X）而不是 messages.list，
        因为 History API 只返回变更，不受邮箱邮件总数影响，更高效。
        """
        from hooks.gmail_auth import get_access_token  # 延迟导入

        token = await get_access_token()                   # 获取当前有效 token
        headers = {"Authorization": f"Bearer {token}"}    # 构造 Authorization 请求头

        # 从配置读取要监听的 Gmail 标签（默认 INBOX）
        # 可配置为 "STARRED"、"IMPORTANT" 等，或自定义标签
        label_id = self.config.get("filter", {}).get("label", "INBOX")

        async with aiohttp.ClientSession() as session:
            # 调用 History API 获取增量变更
            # historyTypes=messageAdded：只关心新增消息，忽略删除/标签变更等事件
            params = {
                "startHistoryId": self._last_history_id,  # 从上次游标开始查询
                "historyTypes":   "messageAdded",          # 只返回新增消息事件
                "labelId":        label_id,                # 过滤指定标签（如 INBOX）
            }
            async with session.get(
                f"{GMAIL_API_BASE}/history",
                headers=headers,
                params=params,
                timeout=aiohttp.ClientTimeout(total=15),   # 超时 15 秒
            ) as resp:
                resp.raise_for_status()
                data = await resp.json()

        # History API 在 startHistoryId 之后无变化时不返回 history 字段
        # 此时只更新 historyId（如果响应里有的话），然后直接返回
        if "history" not in data:
            if "historyId" in data:
                # 更新游标，即使无新邮件也要推进，防止游标停滞导致后续遗漏
                self._last_history_id = str(data["historyId"])
            return

        # 从 history 列表中收集所有新增消息的 ID
        # 一次轮询可能包含多封新邮件（如短时间内收到多封）
        new_msg_ids: List[str] = []
        for history in data.get("history", []):
            # messagesAdded 是当次 history 项中新增的消息列表
            for added in history.get("messagesAdded", []):
                new_msg_ids.append(added["message"]["id"])  # 提取消息 ID

        # 更新 historyId 游标到最新位置（History API 返回的 historyId 是本次的最新值）
        if "historyId" in data:
            self._last_history_id = str(data["historyId"])

        # 依次处理每封新邮件（串行处理，避免并发时 API 配额超限）
        for msg_id in new_msg_ids:
            await self._process_email(msg_id)

    async def _process_email(self, message_id: str) -> None:
        """
        获取单封邮件的完整内容，匹配过滤规则，触发 Agent。
        
        参数：
            message_id: Gmail 消息 ID（从 History API 获取）
        """
        from hooks.gmail_auth import get_access_token  # 延迟导入

        token = await get_access_token()  # 每封邮件重新获取 token，确保 token 始终有效

        async with aiohttp.ClientSession() as session:
            # format=full：返回完整邮件（含 headers 和 body），而非 metadata/minimal
            async with session.get(
                f"{GMAIL_API_BASE}/messages/{message_id}",
                headers={"Authorization": f"Bearer {token}"},
                params={"format": "full"},                     # 需要完整内容才能提取正文
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                resp.raise_for_status()
                msg_data = await resp.json()

        # 解析邮件，提取结构化字段
        email = _parse_email_message(msg_data)

        # 检查邮件是否匹配过滤规则（发件人白名单、主题关键词等）
        if not self._matches_filter(email):
            logger.debug(
                f"[Gmail] 邮件不匹配过滤规则，跳过: from={email.get('from', '')[:30]}"
                f" subject={email.get('subject', '')[:30]}"
            )
            return  # 不匹配则静默跳过，不触发 Agent

        # 从配置读取 prompt 模板，支持用户自定义触发词
        # {from}, {subject}, {date}, {body} 是模板变量，对应邮件字段
        template = self.config.get(
            "agent_prompt_template",
            "你收到了一封邮件，请分析并决定处理方式：\n\n"
            "发件人：{from}\n主题：{subject}\n时间：{date}\n\n正文：\n{body}",
        )

        # 用邮件字段填充模板，生成最终 prompt
        # 使用 **email 解包传入所有字段（from/subject/date/body 等）
        try:
            prompt = template.format(**email)
        except KeyError as e:
            # 模板变量与邮件字段不匹配时给出警告，用默认格式兜底
            logger.warning(f"[Gmail] prompt 模板变量 {e} 不存在，使用默认模板")
            prompt = (
                f"你收到了一封邮件，请分析并决定处理方式：\n\n"
                f"发件人：{email.get('from', '')}\n"
                f"主题：{email.get('subject', '')}\n"
                f"时间：{email.get('date', '')}\n\n"
                f"正文：\n{email.get('body', '')}"
            )

        logger.info(
            f"[Gmail] 触发 Agent，邮件：{email.get('subject', '')[:50]}"
            f"（from={email.get('from', '')[:30]}）"
        )

        # 调用 server.py 注入的 trigger_agent 回调，将 prompt 和邮件上下文传入 Agent
        # context 字典供 Agent 或后续处理使用（如记录原始邮件数据）
        await self.trigger_agent(prompt, {"email": email})

    def _matches_filter(self, email: dict) -> bool:
        """
        检查邮件是否匹配 config.json 配置的过滤规则。
        
        规则优先级（AND 逻辑，所有规则都必须满足）：
          1. from（发件人白名单）：配置为空时跳过此规则（接受所有发件人）
          2. subject_contains（主题关键词）：配置为空时跳过（不过滤主题）
        
        参数：
            email: _parse_email_message 返回的邮件字典
        
        返回：
            True = 邮件匹配，应触发 Agent
            False = 邮件不匹配，跳过
        """
        filter_cfg = self.config.get("filter", {})  # 读取 filter 配置块

        # ── 过滤规则 1：发件人白名单 ───────────────────────────────────────────
        allowed_from: List[str] = filter_cfg.get("from", [])
        if allowed_from:
            # 白名单非空时才过滤（空列表 = 接受所有发件人）
            sender = email.get("from", "").lower()  # 统一转小写，做大小写无关匹配
            # 使用 in 而非完全匹配，支持 "example.com" 匹配 "Name <name@example.com>"
            if not any(f.lower() in sender for f in allowed_from):
                return False  # 发件人不在白名单，拒绝

        # ── 过滤规则 2：主题关键词 ─────────────────────────────────────────────
        subject_contains: List[str] = filter_cfg.get("subject_contains", [])
        if subject_contains:
            # 关键词非空时才过滤（空列表 = 不过滤主题）
            subject_lower = email.get("subject", "").lower()  # 转小写做大小写无关匹配
            # 任意一个关键词命中即通过（OR 逻辑）
            if not any(kw.lower() in subject_lower for kw in subject_contains):
                return False  # 主题不含任何关键词，拒绝

        return True  # 所有已配置的规则均满足，允许触发 Agent
