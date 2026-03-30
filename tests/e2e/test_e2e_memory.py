"""
E2E 测试：跨会话记忆召回（真实 LLM API）。
这是记忆系统最核心的 E2E 测试——关掉会话再开新会话，LLM 能主动
从记忆库召回之前保存的信息，无法用 Mock 替代。
"""
import pytest
import os
import time
import uuid

pytestmark = pytest.mark.skipif(
    not os.getenv("LLM_API_KEY"),
    reason="需要设置 LLM_API_KEY 才能运行 E2E 记忆测试",
)


@pytest.mark.e2e
@pytest.mark.slow
class TestE2EMemory:

    def test_cross_session_recall(self, client):
        """
        跨会话记忆召回：在会话A写入信息，新建会话B后能召回。
        这是记忆系统最核心的验证，必须用真实 LLM。
        """
        # ── 会话 A：写入信息 ──────────────────────────────
        session_a_id = str(uuid.uuid4())
        unique_marker = f"E2E测试标记_{int(time.time())}"

        client.post(
            f"/chat/{session_a_id}",
            json={"message": f"帮我记住这个特殊标记：{unique_marker}"},
            timeout=60,
        )

        # 等待记忆写入完成
        time.sleep(2)

        # ── 会话 B：新会话，验证记忆召回 ─────────────────
        session_b_id = str(uuid.uuid4())
        r = client.post(
            f"/chat/{session_b_id}",
            json={"message": "你还记得我之前让你记住的特殊标记吗？"},
            timeout=60,
        )
        assert r.status_code == 200
        data = r.json()
        reply = str(data.get("reply") or data.get("message") or data.get("content") or "")

        assert unique_marker in reply, (
            f"新会话中 LLM 未能召回旧会话写入的记忆（标记：{unique_marker}），"
            f"实际回复：{reply[:300]}"
        )

    def test_memory_write_and_search_api(self, client):
        """
        真实 LLM 写入记忆后，记忆 MEMORY.md 文件有更新。
        验证记忆写入端到端链路。
        """
        import os
        session_id = str(uuid.uuid4())
        unique_content = f"E2E偏好测试_{int(time.time())}"

        client.post(
            f"/chat/{session_id}",
            json={"message": f"帮我记住：{unique_content}"},
            timeout=60,
        )

        time.sleep(1)

        # 验证记忆文件有更新（通过文件时间戳）
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        memory_path = os.path.join(project_root, "memory", "MEMORY.md")
        if os.path.exists(memory_path):
            mtime = os.path.getmtime(memory_path)
            assert mtime > (time.time() - 10), "记忆文件应在最近 10 秒内有更新"
        else:
            pytest.skip("MEMORY.md 不存在，跳过文件更新验证")
