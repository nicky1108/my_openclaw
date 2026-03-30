# tools/link_understanding.py
# Link 理解：自动提取 URL 的 og/meta 元数据
# Step 69 新增：增强消息上下文，让 LLM 理解链接内容

import re
import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

# 模块级 logger
logger = logging.getLogger(__name__)

# URL 匹配正则：匹配 http/https 开头的 URL
# 排除常见的中英文右括号、引号等（这些通常不是 URL 的一部分）
URL_PATTERN = re.compile(r'https?://[^\s<>"\'）】\]]+')

# 配置常量
MAX_URLS_PER_MESSAGE = 3      # 每条消息最多处理的 URL 数量（避免处理过多链接）
CACHE_TTL_HOURS = 24          # 缓存有效期（小时），同一 URL 24 小时内不重复请求
FETCH_TIMEOUT_SECONDS = 3.0   # HTTP 请求超时时间（秒），超时不阻塞消息处理

# 简单内存缓存：url → (metadata, expire_time)
# 使用内存缓存而非磁盘缓存，因为元数据时效性要求不高
_cache: dict = {}


@dataclass
class LinkMetadata:
    """
    链接元数据结构
    
    字段说明：
    - url: 原始链接地址
    - title: 页面标题（优先 og:title，其次 <title>）
    - description: 页面描述（优先 og:description，其次 meta description）
    - author: 作者信息
    - published_at: 发布时间
    - error: 错误信息（请求失败时填充）
    """
    url: str
    title: Optional[str] = None
    description: Optional[str] = None
    author: Optional[str] = None
    published_at: Optional[str] = None
    error: Optional[str] = None


def extract_urls(text: str) -> list[str]:
    """
    从文本中提取所有 URL
    
    参数：
        text: 输入文本
        
    返回：
        URL 列表（保持出现顺序）
    """
    return URL_PATTERN.findall(text)


async def fetch_link_metadata(url: str) -> LinkMetadata:
    """
    获取单个 URL 的元数据
    
    优先级：og:tag > HTML meta > 页面标题
    带缓存，同 URL 24 小时内不重复请求
    
    参数：
        url: 要获取元数据的 URL
        
    返回：
        LinkMetadata 对象
    """
    # 检查缓存是否存在且未过期
    if url in _cache:
        meta, expire_time = _cache[url]
        if datetime.now() < expire_time:
            logger.debug(f"[LinkUnderstanding] 使用缓存: {url[:50]}...")
            return meta  # 缓存命中，直接返回

    try:
        import aiohttp

        # 模拟浏览器 User-Agent，避免被某些网站拒绝
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml",  # 只接受 HTML 响应
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(
                url, 
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=FETCH_TIMEOUT_SECONDS),
                allow_redirects=True,   # 自动跟随重定向
                max_redirects=3,        # 最多 3 次重定向
            ) as resp:
                if resp.status != 200:
                    # 非 200 响应，记录错误并缓存 1 小时（避免频繁请求失败的 URL）
                    meta = LinkMetadata(url=url, error=f"HTTP {resp.status}")
                    _cache[url] = (meta, datetime.now() + timedelta(hours=1))
                    return meta

                # 只读前 100KB（避免下载超大页面浪费带宽和时间）
                html = await resp.content.read(1024 * 100)
                # 解码为字符串，忽略无效字节
                html = html.decode("utf-8", errors="ignore")

        # 解析 HTML 提取元数据
        meta = _parse_metadata(url, html)

    except asyncio.TimeoutError:
        # 请求超时，不阻塞消息处理
        meta = LinkMetadata(url=url, error="请求超时")
        logger.warning(f"[LinkUnderstanding] 请求超时: {url[:50]}...")
    except Exception as e:
        # 其他异常（网络错误、SSL 错误等）
        meta = LinkMetadata(url=url, error=str(e)[:80])
        logger.warning(f"[LinkUnderstanding] 请求失败: {url[:50]}... - {e}")

    # 写入缓存（成功和失败都缓存，避免重复请求失败的 URL）
    _cache[url] = (meta, datetime.now() + timedelta(hours=CACHE_TTL_HOURS))
    return meta


def _parse_metadata(url: str, html: str) -> LinkMetadata:
    """
    从 HTML 提取 og:tags 和 meta 信息
    
    解析优先级：
    1. Open Graph 标签（og:title, og:description 等）
    2. 标准 meta 标签（description, author 等）
    3. HTML <title> 标签
    
    参数：
        url: 原始 URL
        html: HTML 内容字符串
        
    返回：
        LinkMetadata 对象
    """

    def get_og(prop: str) -> Optional[str]:
        """
        提取 og: 标签（Open Graph 协议）
        
        支持两种属性顺序：
        <meta property="og:title" content="...">
        <meta content="..." property="og:title">
        """
        # 尝试 property 在前
        m = re.search(
            rf'<meta[^>]+property=["\']og:{re.escape(prop)}["\'][^>]+content=["\'](.*?)["\']',
            html, re.IGNORECASE
        )
        if not m:
            # 尝试 content 在前
            m = re.search(
                rf'<meta[^>]+content=["\'](.*?)["\'][^>]+property=["\']og:{re.escape(prop)}["\']',
                html, re.IGNORECASE
            )
        return m.group(1).strip() if m else None

    def get_meta(name: str) -> Optional[str]:
        """
        提取 meta name 标签
        如 <meta name="description" content="...">
        """
        m = re.search(
            rf'<meta[^>]+name=["\'](?:description|{re.escape(name)})["\'][^>]+content=["\'](.*?)["\']',
            html, re.IGNORECASE
        )
        return m.group(1).strip() if m else None

    # 提取标题（优先 og:title，其次 <title>）
    title = get_og("title")
    if not title:
        # 尝试从 <title> 标签提取
        m = re.search(r'<title[^>]*>(.*?)</title>', html, re.IGNORECASE | re.DOTALL)
        if m:
            # 去除多余空白
            title = re.sub(r'\s+', ' ', m.group(1).strip())

    # 提取描述（优先 og:description，其次 meta description）
    description = get_og("description") or get_meta("description")
    
    # 提取作者
    author = get_og("author") or get_meta("author")
    
    # 提取发布时间
    published_at = get_og("published_time") or get_og("article:published_time")

    # 清理内容（解码 HTML 实体，截断过长内容）
    if title:
        title = _decode_html_entities(title)[:100]  # 标题最长 100 字符
    if description:
        description = _decode_html_entities(description)[:200]  # 描述最长 200 字符

    return LinkMetadata(
        url=url, 
        title=title, 
        description=description,
        author=author, 
        published_at=published_at,
    )


def _decode_html_entities(text: str) -> str:
    """
    解码常见 HTML 实体
    如 &amp; → &, &lt; → <, &quot; → "
    """
    import html
    return html.unescape(text)


async def enrich_message_links(content: str, config: dict = None) -> str:
    """
    检测消息里的 URL，并发提取元数据，追加到消息末尾
    
    参数：
        content: 原始消息内容
        config: 配置字典（可选），支持以下配置：
            - link_understanding.enabled: 是否启用
            - link_understanding.max_urls_per_message: 最大 URL 数量
            
    返回：
        增强后的消息内容（在末尾追加 [链接摘要] 段落）
    """
    # 检查是否启用
    if config:
        link_cfg = config.get("link_understanding", {})
        if not link_cfg.get("enabled", True):
            return content  # 未启用，直接返回原内容
        max_urls = link_cfg.get("max_urls_per_message", MAX_URLS_PER_MESSAGE)
    else:
        max_urls = MAX_URLS_PER_MESSAGE
    
    # 提取 URL
    urls = extract_urls(content)
    if not urls:
        return content  # 没有 URL，直接返回原内容

    # 限制处理数量
    urls = urls[:max_urls]

    # 并发提取元数据（提高效率，不阻塞其他 URL）
    tasks = [fetch_link_metadata(url) for url in urls]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # 格式化摘要
    summaries = []
    for result in results:
        # 跳过异常和错误结果
        if isinstance(result, Exception):
            continue
        if not isinstance(result, LinkMetadata):
            continue
        if result.error:
            continue  # 有错误的跳过
            
        # 构建摘要
        parts = []
        if result.title:
            parts.append(f"《{result.title}》")
        if result.author:
            parts.append(f"作者：{result.author}")
        if result.published_at:
            parts.append(f"发布：{result.published_at[:10]}")  # 只取日期部分
        if result.description:
            parts.append(f"— {result.description[:100]}")  # 描述截断
        
        if parts:
            summaries.append(f"• " + " | ".join(parts))

    # 追加摘要到消息末尾
    if summaries:
        link_block = "\n[链接摘要]\n" + "\n".join(summaries)
        logger.info(f"[LinkUnderstanding] 提取了 {len(summaries)} 个链接的元数据")
        return content + link_block

    return content


def get_cache_stats() -> dict:
    """
    获取缓存统计信息（用于调试和监控）
    
    返回：
        缓存统计字典
    """
    return {
        "total_cached": len(_cache),
        "cache_entries": list(_cache.keys())[:10],  # 最多显示 10 个
    }


def clear_cache():
    """清空缓存（用于测试）"""
    global _cache
    _cache = {}
    logger.info("[LinkUnderstanding] 缓存已清空")
