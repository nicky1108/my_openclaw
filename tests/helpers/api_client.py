"""
封装 my_openclaw HTTP 和 WebSocket 调用，供集成测试使用。

实际路由对照：
- GET  /api/sessions              — 会话列表
- GET  /api/sessions/{id}/history — 会话历史消息
- POST /chat/{session_id}         — 发送消息（同步）
- WS   /ws/{session_id}           — 消息 WebSocket（流式）
- GET  /api/overview              — 概览统计
- GET  /skills                    — Skill 列表
- GET  /api/logs                  — 日志查询
- GET  /api/logs/stats            — 日志统计
"""
import json
import uuid
import httpx
from typing import Optional


BASE_URL = "http://localhost:8765"


class APIClient:
    """my_openclaw HTTP API 封装。"""

    def __init__(self, base_url: str = BASE_URL):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url, timeout=60, follow_redirects=True
        )

    # ── 会话相关 ──────────────────────────────────────────────────────────────
    def list_sessions(self) -> list:
        """列出所有会话（GET /api/sessions）。"""
        r = self._client.get("/api/sessions")
        r.raise_for_status()
        return r.json()

    def get_session_history(self, session_id: str) -> list:
        """获取会话历史消息（GET /api/sessions/{id}/history）。"""
        r = self._client.get(f"/api/sessions/{session_id}/history")
        r.raise_for_status()
        return r.json()

    # ── 消息相关 ──────────────────────────────────────────────────────────────
    def send_message(self, session_id: str, content: str) -> dict:
        """向指定会话发送消息（POST /chat/{session_id}）。"""
        r = self._client.post(
            f"/chat/{session_id}",
            json={"message": content},
        )
        r.raise_for_status()
        return r.json()

    def new_session_id(self) -> str:
        """生成一个新的 session_id（UUID，my_openclaw 按需创建）。"""
        return str(uuid.uuid4())

    # ── Overview 相关 ─────────────────────────────────────────────────────────
    def overview(self) -> dict:
        """获取概览统计数据（GET /api/overview）。"""
        r = self._client.get("/api/overview")
        r.raise_for_status()
        return r.json()

    # ── Skill 相关 ────────────────────────────────────────────────────────────
    def list_skills(self) -> dict:
        """列出已安装的 Skill（GET /skills）。返回 {system_skills: [...], user_templates: [...]}。"""
        r = self._client.get("/skills")
        r.raise_for_status()
        return r.json()

    # ── Cron 相关 ─────────────────────────────────────────────────────────────
    def list_crons(self) -> list:
        """列出定时任务（GET /api/crons，如存在）。"""
        r = self._client.get("/api/crons")
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return r.json()

    # ── 日志相关 ──────────────────────────────────────────────────────────────
    def get_logs(
        self,
        level: Optional[str] = None,
        module: Optional[str] = None,
        keyword: Optional[str] = None,
        limit: int = 50,
    ) -> dict:
        """查询日志（GET /api/logs）。"""
        params = {"limit": limit}
        if level:
            params["level"] = level
        if module:
            params["module"] = module
        if keyword:
            params["keyword"] = keyword
        r = self._client.get("/api/logs", params=params)
        r.raise_for_status()
        return r.json()

    def get_log_stats(self) -> dict:
        """获取日志统计（GET /api/logs/stats）。"""
        r = self._client.get("/api/logs/stats")
        r.raise_for_status()
        return r.json()

    # ── 配置相关 ──────────────────────────────────────────────────────────────
    def get_llm_config(self) -> dict:
        """获取 LLM 配置（GET /api/config/llm）。"""
        r = self._client.get("/api/config/llm")
        r.raise_for_status()
        return r.json()

    def get_channels_config(self) -> dict:
        """获取渠道配置（GET /api/config/channels）。"""
        r = self._client.get("/api/config/channels")
        r.raise_for_status()
        return r.json()

    def get_usage(self) -> dict:
        """获取用量统计（GET /api/usage）。"""
        r = self._client.get("/api/usage")
        r.raise_for_status()
        return r.json()

    # ── Admin 相关 ────────────────────────────────────────────────────────────
    def get_hooks(self) -> dict:
        """获取 Hooks 信息（GET /admin/hooks）。"""
        r = self._client.get("/admin/hooks")
        r.raise_for_status()
        return r.json()

    def get_bootstrap_budget(self) -> dict:
        """获取 Bootstrap 预算（GET /admin/bootstrap-budget）。"""
        r = self._client.get("/admin/bootstrap-budget")
        r.raise_for_status()
        return r.json()

    def get_channels(self) -> dict:
        """获取渠道状态（GET /admin/channels）。"""
        r = self._client.get("/admin/channels")
        r.raise_for_status()
        return r.json()

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
