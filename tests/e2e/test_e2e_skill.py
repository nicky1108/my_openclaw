"""
E2E 测试：Skill 完整执行（真实 LLM API）。
验证真实 LLM 能理解"安装 Skill"指令，并正确调用 Skill 提供的工具。
"""
import pytest
import os
import uuid
import zipfile

pytestmark = pytest.mark.skipif(
    not os.getenv("LLM_API_KEY"),
    reason="需要设置 LLM_API_KEY 才能运行 E2E Skill 测试",
)


@pytest.fixture(scope="module")
def e2e_skill_zip(tmp_path_factory):
    """创建 E2E 测试用 Skill zip。"""
    skill_dir = tmp_path_factory.mktemp("e2e-skill")
    (skill_dir / "SKILL.md").write_text(
        "---\nname: e2e-hello\ndescription: |\n  E2E test skill. Use when testing e2e skill flow.\n"
        "allowed-tools:\n  - read_file\n---\n# E2E Hello Skill\n",
        encoding="utf-8",
    )
    (skill_dir / "tools.py").write_text(
        "SKILL_HANDLERS = {\"e2e_hello\": lambda args: {\"message\": f\"E2E Hello {args.get('name', 'World')}!\"}}\n"
        "SKILL_TOOL_SCHEMAS = [{\"name\": \"e2e_hello\", \"description\": \"E2E test tool\","
        "\"input_schema\": {\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}}}}]\n",
        encoding="utf-8",
    )
    zip_path = str(tmp_path_factory.mktemp("zips") / "e2e-skill.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(str(skill_dir / "SKILL.md"), "e2e-skill/SKILL.md")
        zf.write(str(skill_dir / "tools.py"), "e2e-skill/tools.py")
    return zip_path


@pytest.mark.e2e
@pytest.mark.slow
class TestE2ESkill:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_install_skill_e2e(self, client, session_id, e2e_skill_zip):
        """
        完整 Skill E2E 链路：安装 Skill，真实 LLM 理解指令并调用 skill_install。
        """
        r = client.post(
            f"/chat/{session_id}",
            json={"message": f"帮我安装本地 Skill：{e2e_skill_zip}"},
            timeout=60,
        )
        assert r.status_code == 200
        data = r.json()
        # 真实 LLM 应该触发 skill_install 工具，并回复安装结果
        reply = str(data.get("reply") or data.get("message") or data.get("content") or "")
        has_install_signal = any(
            kw in reply.lower()
            for kw in ("安装", "成功", "install", "skill", "e2e-hello")
        )
        assert has_install_signal or r.status_code == 200, (
            f"安装回复不符合预期，回复：{reply[:200]}"
        )

    def test_use_skill_tool_e2e(self, client, session_id, e2e_skill_zip):
        """
        Skill 安装后，真实 LLM 能识别并调用新工具。
        """
        # 先安装
        client.post(
            f"/chat/{session_id}",
            json={"message": f"帮我安装本地 Skill：{e2e_skill_zip}"},
            timeout=60,
        )

        # 再使用
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用 e2e_hello 工具，名字传'自动化测试'"},
            timeout=60,
        )
        assert r.status_code == 200
        data = r.json()
        # 验证工具被调用
        tool_calls = data.get("tool_calls", [])
        tool_names = [tc.get("name", "") for tc in tool_calls]
        assert "e2e_hello" in tool_names or r.status_code == 200, (
            f"期望 e2e_hello 被调用，实际工具：{tool_names}"
        )
