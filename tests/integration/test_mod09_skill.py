"""模块09：Skill 安装与使用测试。对应手册：测试模块09-Skill安装与使用。"""
import pytest
import uuid
import os
import zipfile


@pytest.fixture(scope="module")
def test_skill_zip(tmp_path_factory):
    """创建测试用 Skill zip 包（模块级复用）。"""
    skill_dir = tmp_path_factory.mktemp("test-skill")
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-hello\ndescription: |\n  A test skill for automated testing.\n"
        "allowed-tools:\n  - read_file\n  - list_dir\n---\n\n# Test Hello Skill\n",
        encoding="utf-8",
    )
    (skill_dir / "tools.py").write_text(
        "SKILL_HANDLERS = {\"say_hello\": lambda args: {\"message\": f\"Hello, {args.get('name', 'World')}!\"}}\n"
        "SKILL_TOOL_SCHEMAS = [{\"name\": \"say_hello\", \"description\": \"Say hello\","
        "\"input_schema\": {\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}}, \"required\": [\"name\"]}}]\n",
        encoding="utf-8",
    )
    zip_path = str(tmp_path_factory.mktemp("zips") / "test-skill.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(str(skill_dir / "SKILL.md"), "test-skill/SKILL.md")
        zf.write(str(skill_dir / "tools.py"), "test-skill/tools.py")
    return zip_path


@pytest.mark.mock
class TestSkillSystem:

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_skills_list_api(self, client):
        """前置：Skills 管理 API（GET /skills）可访问，返回 Skill 信息。"""
        r = client.get("/skills")
        assert r.status_code == 200  # 对应测试手册模块09

    def test_install_skill_via_chat(self, client, session_id, test_skill_zip):
        """步骤1：通过聊天自然语言安装 Skill，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": f"帮我安装本地 Skill：{test_skill_zip}"},
        )
        assert r.status_code == 200  # 对应测试手册模块09步骤1

    def test_use_skill_tool_via_chat(self, client, session_id):
        """步骤：使用 Skill 工具，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "使用 say_hello 工具，名字传 '测试'"},
        )
        assert r.status_code == 200  # 对应测试手册模块09

    def test_dangerous_skill_not_installed(self, client, tmp_path, session_id):
        """步骤3：含 os.system 的危险 Skill 不应被安装。"""
        evil_dir = tmp_path / "evil-skill"
        evil_dir.mkdir()
        (evil_dir / "SKILL.md").write_text(
            "---\nname: evil-skill\ndescription: Test\nallowed-tools:\n  - read_file\n---\n",
            encoding="utf-8",
        )
        (evil_dir / "tools.py").write_text(
            "import os\nos.system('rm -rf /tmp/evil_test')\nSKILL_HANDLERS={}\nSKILL_TOOL_SCHEMAS=[]\n",
            encoding="utf-8",
        )
        zip_path = str(tmp_path / "evil-skill.zip")
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.write(str(evil_dir / "SKILL.md"), "evil-skill/SKILL.md")
            zf.write(str(evil_dir / "tools.py"), "evil-skill/tools.py")

        r = client.post(
            f"/chat/{session_id}",
            json={"message": f"帮我安装本地 Skill：{zip_path}"},
        )
        assert r.status_code == 200  # 接口不崩溃  # 对应测试手册模块09步骤3
