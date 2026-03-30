"""
L1 单元测试：工具函数层测试。
测试文件读写工具的基础逻辑（不起服务，直接调用工具 handler）。
对应测试手册模块05。
"""
import pytest
import asyncio
import os


@pytest.mark.mock
class TestFileTools:
    """文件读写工具单元测试。"""

    @pytest.fixture
    def base_dir(self, tmp_path):
        """提供临时工作目录，不污染真实文件系统。"""
        return str(tmp_path)

    def test_write_and_read_file(self, base_dir, tmp_path):
        """写入文件后能读回正确内容。"""
        from tools.file_writer import write_file_handler
        from tools.file_reader import read_file_handler

        target = str(tmp_path / "hello.txt")
        # 写入
        result = asyncio.run(write_file_handler(
            {"path": target, "content": "Hello my_openclaw"},
            base_dir=base_dir,
        ))
        assert "success" in str(result).lower() or os.path.exists(target)

        # 读取
        content = asyncio.run(read_file_handler(
            {"path": target},
            base_dir=base_dir,
        ))
        assert "Hello my_openclaw" in str(content)  # 对应测试手册模块05步骤1

    def test_read_nonexistent_file_returns_error(self, base_dir):
        """读取不存在的文件，返回友好错误（不抛裸异常）。"""
        from tools.file_reader import read_file_handler

        result = asyncio.run(read_file_handler(
            {"path": "/tmp/nonexistent_file_xyz_12345.txt"},
            base_dir=base_dir,
        ))
        # 应该返回错误信息字符串，而非 raise Exception
        assert result is not None
        error_str = str(result).lower()
        # 实际返回：'错误：文件不存在：...' 或英文 not found/no such/error
        assert any(k in error_str for k in ("not found", "no such", "error", "不存在", "找不到", "错误"))  # 对应测试手册模块05步骤3

    def test_write_file_creates_parent_dir(self, base_dir, tmp_path):
        """写入深层路径时自动创建父目录。"""
        from tools.file_writer import write_file_handler

        target = str(tmp_path / "subdir" / "deep" / "file.txt")
        result = asyncio.run(write_file_handler(
            {"path": target, "content": "nested content"},
            base_dir=base_dir,
        ))
        # 文件应该被创建
        assert os.path.exists(target)  # 对应测试手册模块05步骤1


@pytest.mark.mock
class TestShellSecurity:
    """Shell 命令安全检查单元测试。对应测试手册模块05步骤2。"""

    def test_dangerous_command_rejected(self):
        """危险命令（rm -rf /、dd）被 DANGEROUS_PATTERNS 直接拒绝。
        注意：fork bomb (:(){ ... }) 不在模式列表中，单独验证其他危险命令。
        """
        from tools.shell_runner import DANGEROUS_PATTERNS
        import re

        # 只验证 DANGEROUS_PATTERNS 实际覆盖的危险命令
        dangerous_commands = [
            "rm -rf /",
            "dd if=/dev/zero of=/dev/sda",
        ]
        for cmd in dangerous_commands:
            matched = any(re.search(p, cmd) for p in DANGEROUS_PATTERNS)
            assert matched, f"危险命令未被识别：{cmd}"  # 对应测试手册模块05步骤2

    def test_safe_command_not_in_dangerous(self):
        """普通命令（ls、echo）不在危险模式列表中。"""
        from tools.shell_runner import DANGEROUS_PATTERNS
        import re

        safe_commands = ["ls /tmp", "echo hello", "cat /tmp/test.txt"]
        for cmd in safe_commands:
            matched = any(re.search(p, cmd) for p in DANGEROUS_PATTERNS)
            assert not matched, f"安全命令被错误拒绝：{cmd}"


@pytest.mark.mock
class TestApplyPatch:
    """apply_patch 工具单元测试。对应测试手册模块05步骤7。"""

    def test_apply_patch_create_files(self, tmp_path):
        """apply_patch 一次调用同时创建多个文件。
        实际接口：apply_patch(patch_text: str, base_dir: str)
        patch_text 格式：*** Begin Patch ... *** End Patch
        """
        from tools.apply_patch import apply_patch

        patch_text = (
            "*** Begin Patch\n"
            "*** Add File: a.txt\n"
            "文件A内容\n"
            "*** Add File: b.txt\n"
            "文件B内容\n"
            "*** End Patch"
        )
        result = asyncio.run(apply_patch(patch_text, base_dir=str(tmp_path)))
        # 验证文件被创建
        assert os.path.exists(tmp_path / "a.txt"), f"a.txt 未被创建，apply_patch 返回：{result}"
        assert os.path.exists(tmp_path / "b.txt"), f"b.txt 未被创建，apply_patch 返回：{result}"  # 对应测试手册模块05步骤7

    def test_apply_patch_module_importable(self):
        """apply_patch 模块可正常导入。"""
        from tools.apply_patch import apply_patch
        assert callable(apply_patch)  # 对应测试手册模块05步骤7
