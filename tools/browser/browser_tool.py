"""
tools/browser/browser_tool.py — Browser 自动化工具（Step 73）

基于 Playwright Chromium 提供 6 个浏览器工具：
  - browser_open       打开网页
  - browser_click      点击元素
  - browser_fill       填写表单
  - browser_screenshot 截图（返回 base64 或保存文件）
  - browser_get_text   提取页面文本（最多 8000 字符）
  - browser_close      关闭页面

设计要点：
  - BrowserManager 单例：懒启动（首次调用时才启动 Chromium）
  - 10 分钟 idle 自动关闭（后台 asyncio 任务每 60 秒检查一次）
  - 优雅降级：Playwright 未安装时导入不报错，调用时返回友好错误信息
"""

import asyncio
import base64
import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)

# 优雅降级：Playwright 未安装时不在 import 阶段崩溃
try:
    from playwright.async_api import async_playwright, Browser, Page
    _PLAYWRIGHT_AVAILABLE = True
except ImportError:
    _PLAYWRIGHT_AVAILABLE = False
    Browser = None  # type: ignore
    Page = None     # type: ignore


# ── BrowserManager 单例 ────────────────────────────────────────────────────────

class BrowserManager:
    """
    全局单例，负责懒启动 Chromium + 维护多个页面 Tab + 10 分钟 idle 自动关闭。

    使用方式：
        mgr = BrowserManager.get_instance()
        page = await mgr.get_or_create_page("default")
    """

    _instance: Optional["BrowserManager"] = None
    _lock: asyncio.Lock = None  # type: ignore  # 在 get_instance 里延迟初始化

    # 10 分钟无操作后自动关闭浏览器
    IDLE_TIMEOUT: float = 600.0

    def __init__(self):
        self._playwright = None          # Playwright 上下文对象
        self._browser: Optional[Browser] = None   # Chromium 浏览器实例
        self._pages: dict[str, Page] = {}         # page_id → Page 映射
        self._last_used: float = 0.0              # 最后一次操作时间戳
        self._watcher_task: Optional[asyncio.Task] = None  # 后台 idle 检查任务

    @classmethod
    def get_instance(cls) -> "BrowserManager":
        """获取单例（懒创建）。"""
        if cls._instance is None:
            if cls._lock is None:
                cls._lock = asyncio.Lock()
            cls._instance = BrowserManager()
        return cls._instance

    # ── 内部方法 ──────────────────────────────────────────────────────────────

    async def _ensure_browser(self) -> Browser:
        """
        懒启动：首次调用时启动 Chromium。
        已启动则直接返回现有 Browser 实例。
        """
        if self._browser is not None and self._browser.is_connected():
            self._touch()
            return self._browser

        logger.info("[BrowserManager] 启动 Chromium...")
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        self._touch()

        # 启动后台 idle 监控任务
        if self._watcher_task is None or self._watcher_task.done():
            self._watcher_task = asyncio.create_task(self._idle_watcher())
            logger.info("[BrowserManager] idle 监控任务已启动")

        logger.info("[BrowserManager] Chromium 已启动")
        return self._browser

    def _touch(self) -> None:
        """更新最后使用时间戳。"""
        self._last_used = time.monotonic()

    async def _idle_watcher(self) -> None:
        """
        后台任务：每 60 秒检查一次是否超过 idle_timeout。
        超时则关闭浏览器释放资源。
        """
        try:
            while True:
                await asyncio.sleep(60)
                if self._browser is None:
                    break  # 浏览器已关闭，退出监控
                idle_sec = time.monotonic() - self._last_used
                if idle_sec >= self.IDLE_TIMEOUT:
                    logger.info(
                        f"[BrowserManager] 空闲超过 {idle_sec:.0f}s，自动关闭浏览器"
                    )
                    await self._close_all()
                    break
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"[BrowserManager] idle_watcher 异常：{e}")

    async def get_or_create_page(self, page_id: str) -> Page:
        """
        获取已有页面 Tab 或创建新 Tab，绑定到 page_id。
        """
        browser = await self._ensure_browser()
        if page_id in self._pages:
            page = self._pages[page_id]
            if not page.is_closed():
                self._touch()
                return page
            # 页面已关闭，移除缓存重建
            del self._pages[page_id]

        page = await browser.new_page()
        self._pages[page_id] = page
        self._touch()
        logger.debug(f"[BrowserManager] 创建新 Tab: {page_id}")
        return page

    async def close_page(self, page_id: str) -> None:
        """关闭指定 page_id 的页面 Tab。"""
        page = self._pages.pop(page_id, None)
        if page and not page.is_closed():
            await page.close()
            logger.debug(f"[BrowserManager] 已关闭 Tab: {page_id}")

    async def _close_all(self) -> None:
        """关闭所有页面和浏览器，重置状态。"""
        for page_id, page in list(self._pages.items()):
            try:
                if not page.is_closed():
                    await page.close()
            except Exception:
                pass
        self._pages.clear()

        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

        # 重置单例，下次调用重新懒启动
        BrowserManager._instance = None
        logger.info("[BrowserManager] 浏览器已完全关闭")


# ── 6 个浏览器工具函数 ─────────────────────────────────────────────────────────

async def browser_open(params: dict) -> dict:
    """
    打开网页。
    参数：url (str), page_id (str, 默认 "default")
    返回：{ok, title, url, error}
    """
    if not _PLAYWRIGHT_AVAILABLE:
        return {"ok": False, "error": "Playwright 未安装，请运行：pip install playwright && playwright install chromium"}

    url: str = params.get("url", "")
    page_id: str = params.get("page_id", "default")

    if not url:
        return {"ok": False, "error": "缺少必填参数 url"}

    try:
        mgr = BrowserManager.get_instance()
        page = await mgr.get_or_create_page(page_id)
        response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        title = await page.title()
        final_url = page.url
        return {"ok": True, "title": title, "url": final_url, "status": response.status if response else None}
    except Exception as e:
        logger.error(f"[browser_open] 错误：{e}")
        return {"ok": False, "error": str(e)}


async def browser_click(params: dict) -> dict:
    """
    点击页面元素。
    参数：selector (str), page_id (str, 默认 "default")
    返回：{ok, error}
    """
    if not _PLAYWRIGHT_AVAILABLE:
        return {"ok": False, "error": "Playwright 未安装"}

    selector: str = params.get("selector", "")
    page_id: str = params.get("page_id", "default")

    if not selector:
        return {"ok": False, "error": "缺少必填参数 selector"}

    try:
        mgr = BrowserManager.get_instance()
        page = await mgr.get_or_create_page(page_id)
        await page.click(selector, timeout=10000)
        return {"ok": True}
    except Exception as e:
        logger.error(f"[browser_click] 错误：{e}")
        return {"ok": False, "error": str(e)}


async def browser_fill(params: dict) -> dict:
    """
    填写表单输入框。
    参数：selector (str), text (str), page_id (str, 默认 "default")
    返回：{ok, error}
    """
    if not _PLAYWRIGHT_AVAILABLE:
        return {"ok": False, "error": "Playwright 未安装"}

    selector: str = params.get("selector", "")
    text: str = params.get("text", "")
    page_id: str = params.get("page_id", "default")

    if not selector:
        return {"ok": False, "error": "缺少必填参数 selector"}

    try:
        mgr = BrowserManager.get_instance()
        page = await mgr.get_or_create_page(page_id)
        await page.fill(selector, text, timeout=10000)
        return {"ok": True}
    except Exception as e:
        logger.error(f"[browser_fill] 错误：{e}")
        return {"ok": False, "error": str(e)}


async def browser_screenshot(params: dict) -> dict:
    """
    对当前页面截图。
    参数：
        page_id (str, 默认 "default")
        full_page (bool, 默认 False) — 是否截取完整页面
        save_path (str, 可选) — 若指定则保存到该路径
    返回：{ok, image_base64, path, error}
        image_base64 为 PNG 的 base64 编码字符串（可直接传给视觉 LLM）
    """
    if not _PLAYWRIGHT_AVAILABLE:
        return {"ok": False, "error": "Playwright 未安装"}

    page_id: str = params.get("page_id", "default")
    full_page: bool = bool(params.get("full_page", False))
    save_path: Optional[str] = params.get("save_path")

    try:
        mgr = BrowserManager.get_instance()
        page = await mgr.get_or_create_page(page_id)

        screenshot_bytes: bytes = await page.screenshot(full_page=full_page)
        image_base64 = base64.b64encode(screenshot_bytes).decode("utf-8")

        saved_path = None
        if save_path:
            with open(save_path, "wb") as f:
                f.write(screenshot_bytes)
            saved_path = save_path
            logger.debug(f"[browser_screenshot] 截图已保存至：{save_path}")

        return {"ok": True, "image_base64": image_base64, "path": saved_path}
    except Exception as e:
        logger.error(f"[browser_screenshot] 错误：{e}")
        return {"ok": False, "error": str(e)}


async def browser_get_text(params: dict) -> dict:
    """
    提取页面文本内容（最多 8000 字符）。
    参数：
        page_id (str, 默认 "default")
        selector (str, 可选) — 若指定则只提取该元素的文本；否则提取整页
    返回：{ok, text, error}
    """
    if not _PLAYWRIGHT_AVAILABLE:
        return {"ok": False, "error": "Playwright 未安装"}

    page_id: str = params.get("page_id", "default")
    selector: Optional[str] = params.get("selector")

    MAX_CHARS = 8000

    try:
        mgr = BrowserManager.get_instance()
        page = await mgr.get_or_create_page(page_id)

        if selector:
            element = await page.query_selector(selector)
            if element is None:
                return {"ok": False, "error": f"找不到元素：{selector}"}
            text = await element.inner_text()
        else:
            # 提取整页可见文本
            text = await page.evaluate("() => document.body.innerText")

        # 截断保护
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS] + f"\n...[已截断，原始长度 {len(text)} 字符]"

        return {"ok": True, "text": text}
    except Exception as e:
        logger.error(f"[browser_get_text] 错误：{e}")
        return {"ok": False, "error": str(e)}


async def browser_close(params: dict) -> dict:
    """
    关闭页面 Tab。
    参数：page_id (str, 默认 "default")，传 "all" 关闭全部并退出浏览器
    返回：{ok, error}
    """
    if not _PLAYWRIGHT_AVAILABLE:
        return {"ok": False, "error": "Playwright 未安装"}

    page_id: str = params.get("page_id", "default")

    try:
        mgr = BrowserManager.get_instance()

        if page_id == "all":
            await mgr._close_all()
            return {"ok": True, "closed": "all"}
        else:
            await mgr.close_page(page_id)
            return {"ok": True, "closed": page_id}
    except Exception as e:
        logger.error(f"[browser_close] 错误：{e}")
        return {"ok": False, "error": str(e)}


# ── Skill 约定导出 ─────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "browser_open":       browser_open,
    "browser_click":      browser_click,
    "browser_fill":       browser_fill,
    "browser_screenshot": browser_screenshot,
    "browser_get_text":   browser_get_text,
    "browser_close":      browser_close,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "browser_open",
        "description": (
            "打开网页并等待页面加载完成。"
            "使用场景：需要访问某个 URL、浏览网页内容、开始 Web 自动化流程时。"
            "示例：browser_open(url='https://example.com', page_id='default')"
        ),
        "parameters": {
            "url": {
                "type": "string",
                "description": "要打开的完整 URL，必须包含 http:// 或 https://",
                "required": True,
            },
            "page_id": {
                "type": "string",
                "description": "页面 Tab 标识符，默认 'default'。可用多个 page_id 并行维护多个 Tab",
                "required": False,
            },
        },
    },
    {
        "name": "browser_click",
        "description": (
            "点击页面上的指定元素。"
            "使用场景：需要点击按钮、链接、下拉菜单等交互元素时。"
            "支持 CSS 选择器（如 'button.submit'）和 Playwright text 选择器（如 'text=登录'）。"
            "示例：browser_click(selector='button[type=submit]', page_id='default')"
        ),
        "parameters": {
            "selector": {
                "type": "string",
                "description": "CSS 选择器或 text=文本 格式的 Playwright 选择器",
                "required": True,
            },
            "page_id": {
                "type": "string",
                "description": "页面 Tab 标识符，默认 'default'",
                "required": False,
            },
        },
    },
    {
        "name": "browser_fill",
        "description": (
            "在页面输入框中填写文本内容。"
            "使用场景：填写搜索框、表单字段、登录用户名/密码（仅用于合规自动化）。"
            "示例：browser_fill(selector='input[name=q]', text='playwright python', page_id='default')"
        ),
        "parameters": {
            "selector": {
                "type": "string",
                "description": "输入框的 CSS 选择器",
                "required": True,
            },
            "text": {
                "type": "string",
                "description": "要填写的文本内容",
                "required": True,
            },
            "page_id": {
                "type": "string",
                "description": "页面 Tab 标识符，默认 'default'",
                "required": False,
            },
        },
    },
    {
        "name": "browser_screenshot",
        "description": (
            "对当前页面截图，返回 PNG base64 编码字符串（可直接传给视觉 LLM 分析）。"
            "使用场景：需要查看页面当前状态、验证 UI 变化、生成视觉报告时。"
            "示例：browser_screenshot(page_id='default', full_page=False)"
        ),
        "parameters": {
            "page_id": {
                "type": "string",
                "description": "页面 Tab 标识符，默认 'default'",
                "required": False,
            },
            "full_page": {
                "type": "boolean",
                "description": "是否截取完整页面（包含滚动区域），默认 false 只截可视区",
                "required": False,
            },
            "save_path": {
                "type": "string",
                "description": "可选文件保存路径，如 '/tmp/screenshot.png'",
                "required": False,
            },
        },
    },
    {
        "name": "browser_get_text",
        "description": (
            "提取页面或指定元素的可见文本内容（最多 8000 字符）。"
            "使用场景：抓取网页内容、读取搜索结果、提取文章正文时。"
            "示例：browser_get_text(page_id='default', selector='article.main')"
        ),
        "parameters": {
            "page_id": {
                "type": "string",
                "description": "页面 Tab 标识符，默认 'default'",
                "required": False,
            },
            "selector": {
                "type": "string",
                "description": "可选 CSS 选择器，不传则提取整页文本",
                "required": False,
            },
        },
    },
    {
        "name": "browser_close",
        "description": (
            "关闭指定页面 Tab，释放资源。"
            "传 page_id='all' 关闭所有 Tab 并退出浏览器进程。"
            "使用场景：完成浏览器操作后清理资源。"
            "示例：browser_close(page_id='default')"
        ),
        "parameters": {
            "page_id": {
                "type": "string",
                "description": "要关闭的 Tab 标识符，默认 'default'；传 'all' 关闭所有 Tab 并退出浏览器",
                "required": False,
            },
        },
    },
]
