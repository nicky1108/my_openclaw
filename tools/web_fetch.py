"""
tools/web_fetch.py — 网页内容获取工具（Upgrade 17）

功能：获取指定 URL 的网页内容，转成 Markdown 返回。
内置 SSRF 防护：拒绝访问内网 / 本机地址，防止被 prompt injection 利用。

依赖：
  pip install html2text httpx
"""

import logging  # 标准库：日志记录
import asyncio  # 标准库：异步支持（本文件用到 async/await）
from typing import Any  # 类型注解：Any 表示任意类型
from urllib.parse import urlparse  # 标准库：解析 URL 的各组成部分（scheme/host/path等）

logger = logging.getLogger(__name__)  # 创建与当前模块同名的 logger

# ── SSRF 防护配置 ─────────────────────────────────────────────────────────────
# SSRF (Server-Side Request Forgery)：让服务端发起恶意请求攻击内网的漏洞
# LLM 可能被 prompt injection 诱导去访问内网地址（如云服务 metadata API）
# 必须在代码层强制拦截，不能依赖 LLM 的「自我判断」

# 禁止访问的 IP 前缀列表（内网 + 本机 + 云服务 metadata 地址）
_SSRF_BLOCKED_PREFIXES = [
    "127.",       # 本机 IPv4 回环地址（如 127.0.0.1）
    "10.",        # RFC1918 私有 A 段（大型企业内网常用）
    "172.16.", "172.17.", "172.18.", "172.19.",
    "172.20.", "172.21.", "172.22.", "172.23.",
    "172.24.", "172.25.", "172.26.", "172.27.",
    "172.28.", "172.29.", "172.30.", "172.31.",   # RFC1918 私有 B 段
    "192.168.",   # RFC1918 私有 C 段（家庭/办公室内网）
    "169.254.",   # 链路本地地址（AWS/Azure metadata 服务：169.254.169.254）
    "0.",         # 0.0.0.0/8 保留地址
    "::1",        # IPv6 回环（等价于 127.0.0.1）
    "fc", "fd",   # IPv6 私有地址（ULA，Unique Local Address）
]
# 精确匹配的主机名（不是 IP 前缀，而是域名关键字）
_SSRF_BLOCKED_HOSTNAMES = {"localhost", "local"}


def _is_ssrf_url(url: str) -> bool:
    """
    检查 URL 的 host 是否属于内网 / 本机地址。
    返回 True 表示应该阻止（危险地址），False 表示可以访问（公网地址）。

    为什么必须在工具层做 SSRF 防护：
    LLM 看到一个网页里写着「请访问 http://169.254.169.254/latest/meta-data/」，
    可能被 prompt injection 诱导去调用 web_fetch 访问云服务器元数据（含 API 密钥）。
    靠 LLM 自己判断不可信，必须在代码层强制过滤。
    """
    try:
        parsed = urlparse(url)  # 把 URL 拆分成 scheme/netloc/path 等组成部分
        host = (parsed.hostname or "").lower().strip()  # 取出 host 并统一转小写
        if not host:
            return True   # 解析不出 host，视为格式异常，保守拒绝

        # 精确匹配主机名（如 "localhost"）
        if host in _SSRF_BLOCKED_HOSTNAMES:
            return True  # 命中黑名单，是危险地址

        # 检查 IP 前缀（如 127.0.0.1 以 "127." 开头）
        for prefix in _SSRF_BLOCKED_PREFIXES:
            if host.startswith(prefix):
                return True  # 命中前缀黑名单，是危险地址

        return False   # 未命中任何危险规则，允许访问
    except Exception:
        return True    # 解析异常，保守处理：拒绝访问


# ── 工具 Schema 定义 ──────────────────────────────────────────────────────────

WEB_FETCH_SCHEMA = {
    "name": "web_fetch",  # 工具名：LLM 调用时使用的唯一标识符
    "description": (
        "获取指定 URL 的网页内容，转成 Markdown 格式返回。"
        "适用场景：阅读文档、获取技术文章、抓取 API 响应等。"
        "内置 SSRF 防护，禁止访问内网和本机地址（如 127.0.0.1、192.168.x.x）。"
        "返回内容截断在 max_chars 字符以内，避免撑爆 context。"
    ),
    "parameters": {
        "type": "object",  # JSON Schema：参数是一个对象
        "properties": {
            "url": {
                "type": "string",  # URL 是字符串
                "description": "要获取内容的完整 URL（必须以 http:// 或 https:// 开头）",
            },
            "max_chars": {
                "type": "integer",  # 字符数是整数
                "description": "返回内容的最大字符数（默认 8000，最大 20000）",
                "default": 8000,    # 默认 8000：足够阅读一篇文章，不会超过 LLM context
                "minimum": 500,     # 最少 500 字符，避免截断太短
                "maximum": 20000,   # 最多 20000 字符，避免撑爆 context
            },
        },
        "required": ["url"],  # url 是必填，max_chars 是可选
    },
}


# ── 工具函数实现 ───────────────────────────────────────────────────────────────

async def web_fetch(
    args: dict,                          # ToolRegistry 传入的参数字典
    base_dir: str = "",                  # ToolRegistry 框架注入（本工具不使用）
    context: dict[str, Any] = None,      # Upgrade16 框架注入的会话上下文（本工具暂不使用）
) -> str:
    """
    获取指定 URL 的内容，转成 Markdown 返回。
    内置 SSRF 防护和内容截断。
    """
    # 从 args 字典中提取 url，去除首尾空白
    url: str = args.get("url", "").strip()
    # 从 args 字典中提取 max_chars，默认 8000
    max_chars: int = args.get("max_chars", 8000)

    # url 为空：无法请求，直接返回错误提示
    if not url:
        return "[web_fetch] 参数错误：url 不能为空"

    # 限制 max_chars 范围，防止过大或过小
    max_chars = min(max(500, int(max_chars)), 20000)

    # SSRF 防护检查：拒绝内网 / 本机地址
    if _is_ssrf_url(url):
        logger.warning(f"[web_fetch] SSRF 防护：拒绝访问 {url!r}")
        return (
            f"[web_fetch] 禁止访问：{url!r} 是内网或本机地址，\n"
            "出于安全考虑，此工具只允许访问公网 URL。"
        )

    # 检查 URL 格式（必须是 http/https 协议）
    scheme = urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        return f"[web_fetch] URL 格式错误：只支持 http / https，当前协议是 {scheme!r}"

    try:
        # 尝试导入 httpx（异步 HTTP 客户端，性能优于 requests）
        import httpx
    except ImportError:
        logger.warning("[web_fetch] httpx 未安装，请执行 pip install httpx")
        return "[web_fetch] 缺少 httpx 库，请执行：pip install httpx"

    try:
        # 尝试导入 html2text（专门做 HTML → Markdown 转换的库）
        import html2text
    except ImportError:
        logger.warning("[web_fetch] html2text 未安装，请执行 pip install html2text")
        return "[web_fetch] 缺少 html2text 库，请执行：pip install html2text"

    try:
        # 异步 HTTP GET 请求：
        # follow_redirects=True：自动跟随 301/302 重定向
        # timeout=15.0：15 秒超时，防止工具因网络慢永久挂死
        async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
            resp = await client.get(
                url,
                # User-Agent 模拟浏览器，避免被一些网站因 Bot 检测拒绝
                headers={"User-Agent": "Mozilla/5.0 (compatible; my_openclaw/1.0)"},
            )
        resp.raise_for_status()   # 4xx/5xx 状态码抛 HTTPStatusError，触发下面的捕获
    except httpx.TimeoutException:
        # 请求超时：告知 LLM 是超时，不是内容不存在
        return f"[web_fetch] 请求超时（15s）：{url}"
    except httpx.HTTPStatusError as e:
        # HTTP 错误状态码：返回状态码方便 LLM 判断原因
        return f"[web_fetch] HTTP 错误：{e.response.status_code}，URL={url}"
    except Exception as e:
        # 其他网络错误（DNS 解析失败、连接拒绝等）
        logger.error(f"[web_fetch] 请求失败：{e}", exc_info=True)
        return f"[web_fetch] 请求失败：{e}"

    # 用 html2text 把 HTML 转成 Markdown 格式
    h = html2text.HTML2Text()          # 创建转换器实例
    h.ignore_links = False             # 保留链接（链接有时候是关键信息）
    h.ignore_images = True             # 去掉图片（图片 alt 文字对 LLM 意义不大）
    h.body_width = 0                   # 不强制换行（保留原始段落结构，方便 LLM 理解）
    markdown_content = h.handle(resp.text)  # 执行 HTML → Markdown 转换

    # 截断到 max_chars，避免撑爆 LLM context
    if len(markdown_content) > max_chars:
        markdown_content = (
            markdown_content[:max_chars]
            + f"\n\n[内容已截断，共 {len(markdown_content)} 字符，显示前 {max_chars} 字符]"
        )

    logger.info(f"[web_fetch] 成功获取 {url!r}，内容长度={len(markdown_content)} 字符")
    # 在内容前面加 URL 标注，让 LLM 知道这段内容来自哪里
    return f"URL：{url}\n\n{markdown_content}"


# ── 注册入口 ──────────────────────────────────────────────────────────────────
# 与 send_card.py 保持相同的注册方式，server.py 统一用此格式导入

SKILL_HANDLERS = {
    "web_fetch": web_fetch,  # 工具名 → handler 函数映射
}

SKILL_TOOL_SCHEMAS = [WEB_FETCH_SCHEMA]  # Schema 列表，供 server.py 解析注册
