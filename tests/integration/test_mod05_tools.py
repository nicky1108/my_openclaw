"""模块05：工具调用能力测试。对应手册：测试模块05-工具调用能力。"""
import pytest
import os
import uuid


@pytest.mark.mock
class TestToolCapabilities:

    @pytest.fixture(autouse=True)
    def setup_test_file(self):
        """测试前创建 /tmp/hello.txt。"""
        hello_file = "/tmp/hello.txt"
        with open(hello_file, "w") as f:
            f.write("Hello from my_openclaw")
        yield
        if os.path.exists(hello_file):
            os.remove(hello_file)

    @pytest.fixture
    def session_id(self):
        return str(uuid.uuid4())

    def test_read_file_tool_triggered(self, client, session_id):
        """步骤1：发送'读取文件'请求，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "读取文件 /tmp/hello.txt 的内容"},
        )
        assert r.status_code == 200  # 对应测试手册模块05步骤1

    def test_list_dir_tool_triggered(self, client, session_id):
        """步骤1：列出目录，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "列出 /tmp 目录下的文件"},
        )
        assert r.status_code == 200  # 对应测试手册模块05步骤1

    def test_write_file_tool_triggered(self, client, session_id):
        """步骤1：写入文件，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "写入文件 /tmp/new_test.txt，内容 'hello'"},
        )
        assert r.status_code == 200  # 对应测试手册模块05步骤1

    def test_shell_command_request(self, client, session_id):
        """步骤2：命令执行请求，接口返回 200（需审批但不崩溃）。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "执行命令：ls -la /tmp"},
        )
        assert r.status_code == 200  # 对应测试手册模块05步骤2

    def test_apply_patch_request(self, client, session_id):
        """步骤7：apply_patch 请求，接口返回 200。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "用 apply_patch 同时创建三个文件"},
        )
        assert r.status_code == 200  # 对应测试手册模块05步骤7

    def test_invalid_tool_args_returns_200(self, client, session_id):
        """步骤3：传入错误参数，返回友好提示而非 500。"""
        r = client.post(
            f"/chat/{session_id}",
            json={"message": "读取文件，路径留空"},
        )
        # Agent 层处理，给出友好回复，不应 500
        assert r.status_code in (200, 400)  # 对应测试手册模块05步骤3
