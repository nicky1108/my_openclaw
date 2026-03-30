"""
全局 pytest fixtures。
负责：连接 my_openclaw 测试服务、注入 Mock LLM、提供 HTTP 客户端。

my_openclaw 实际路由说明：
- GET  /api/sessions              — 列出所有会话
- GET  /api/sessions/{id}/history — 获取会话历史消息
- POST /chat/{session_id}         — 发送消息（HTTP 同步）
- WS   /ws/{session_id}           — 发送消息（WebSocket 流式）
- GET  /api/overview              — 概览统计
- GET  /skills                    — Skill 列表
- GET  /api/logs                  — 日志查询（Step 77 新增）
- GET  /api/logs/stats            — 日志统计（Step 77 新增）
- GET  /health                    — 健康检查（中间件层放行）
"""
import os
import sys
import time
import pytest
import httpx

# 把项目根目录加入 sys.path，确保能 import 项目模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ─── 配置 ─────────────────────────────────────────────────────────────────────
# 服务地址：默认连接正在运行的 my_openclaw（端口 8765）
# 如需改端口：TEST_BASE_URL=http://localhost:8765 pytest
TEST_BASE_URL = os.getenv("TEST_BASE_URL", "http://localhost:8765")
TEST_WS_URL   = os.getenv("TEST_WS_URL",   "ws://localhost:8765")


@pytest.fixture(scope="session", autouse=True)
def app_server():
    """
    session 级别 fixture：验证 my_openclaw 服务已启动。
    本测试框架默认连接已运行的服务（开发时手动启动），不自动拉起进程。
    如需自动启动，设置 AUTOSTART=1 环境变量。
    """
    autostart = os.getenv("AUTOSTART", "0") == "1"

    if autostart:
        import subprocess
        proc = subprocess.Popen(
            ["python3", "server.py"],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        # 等待服务就绪（最多 20 秒）
        for _ in range(20):
            try:
                r = httpx.get(f"{TEST_BASE_URL}/health", timeout=1)
                if r.status_code < 500:
                    break
            except Exception:
                time.sleep(1)
        yield
        proc.terminate()
        proc.wait(timeout=5)
        return

    # 默认模式：验证服务已启动
    try:
        r = httpx.get(f"{TEST_BASE_URL}/health", timeout=3)
    except Exception:
        try:
            # /health 可能不存在，试 /
            r = httpx.get(f"{TEST_BASE_URL}/", timeout=3)
        except Exception as e:
            pytest.skip(f"my_openclaw 服务未启动（{TEST_BASE_URL}），跳过集成测试。启动后重试。\n{e}")
            return
    yield


@pytest.fixture
def client():
    """同步 HTTP 客户端 fixture，每个测试函数独立实例。默认超时 60s 适应真实 LLM 调用。"""
    with httpx.Client(base_url=TEST_BASE_URL, timeout=60, follow_redirects=True) as c:
        yield c


@pytest.fixture
async def async_client():
    """异步 HTTP 客户端 fixture，用于 SSE / 流式接口测试。默认超时 60s。"""
    async with httpx.AsyncClient(base_url=TEST_BASE_URL, timeout=60) as c:
        yield c


@pytest.fixture
def mock_llm(monkeypatch):
    """
    注入 Mock LLM，替换真实 LLM 调用。
    my_openclaw 使用 agents/llm_client.py 中的 LLMClient。
    """
    from tests.helpers.mock_llm import MockLLMClient
    # 替换所有可能的 LLM Client 路径
    for target in [
        "agents.llm_client.LLMClient",
        "core.llm_client.LLMClient",
    ]:
        try:
            monkeypatch.setattr(target, MockLLMClient)
        except AttributeError:
            pass
    return MockLLMClient()


@pytest.fixture
def issue_recorder():
    """
    问题记录器 fixture：测试失败时调用记录到 ISSUES.md。
    """
    from tests.helpers.issue_recorder import IssueRecorder
    issues_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "ISSUES.md"
    )
    template_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "ISSUE_TEMPLATE.md"
    )
    return IssueRecorder(issues_path=issues_path, template_path=template_path)


# 自动收集失败测试的 hook
from tests.helpers.issue_recorder import pytest_sessionfinish  # noqa: F401, E402
