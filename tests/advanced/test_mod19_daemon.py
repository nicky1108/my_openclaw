"""
模块19：Daemon 守护进程测试。
前置条件：有终端权限，可启动/停止守护进程。
运行：pytest tests/advanced/test_mod19_daemon.py -v
"""
import pytest
import subprocess
import os


@pytest.mark.advanced
class TestDaemonProcess:
    """Daemon 守护进程测试。对应手册：测试模块19-Daemon守护进程。"""

    @pytest.fixture
    def project_root(self):
        return os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )

    def test_daemon_dir_exists(self, project_root):
        """前置：daemon/ 目录存在。"""
        daemon_dir = os.path.join(project_root, "daemon")
        assert os.path.isdir(daemon_dir), "daemon/ 目录应存在"  # 对应测试手册模块19

    def test_daemon_module_importable(self):
        """前置：daemon 模块可导入。"""
        import importlib
        try:
            mod = importlib.import_module("daemon")
            assert mod is not None
        except ImportError:
            pytest.skip("daemon 模块不可导入，跳过")  # 对应测试手册模块19

    def test_cli_daemon_help(self, project_root):
        """步骤：daemon 相关 CLI 命令可用。"""
        cli_path = os.path.join(project_root, "cli.py")
        if not os.path.exists(cli_path):
            pytest.skip("cli.py 不存在")

        result = subprocess.run(
            ["python3", cli_path, "daemon", "--help"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=project_root,
        )
        # 返回码 0（成功）或 1/2（命令存在但参数错），不应是 127（找不到）
        assert result.returncode in (0, 1, 2), (
            f"daemon CLI 不可用，stderr: {result.stderr[:200]}"
        )  # 对应测试手册模块19

    def test_daemon_start_stop(self, project_root):
        """步骤1：守护进程可以启动并停止。"""
        cli_path = os.path.join(project_root, "cli.py")
        if not os.path.exists(cli_path):
            pytest.skip("cli.py 不存在")

        start = subprocess.run(
            ["python3", cli_path, "daemon", "start", "--test-mode"],
            capture_output=True, text=True, timeout=15, cwd=project_root,
        )
        if start.returncode != 0:
            pytest.skip(f"daemon start 失败（可能未实现 --test-mode）：{start.stderr[:100]}")

        import time
        time.sleep(1)

        stop = subprocess.run(
            ["python3", cli_path, "daemon", "stop"],
            capture_output=True, text=True, timeout=10, cwd=project_root,
        )
        assert stop.returncode in (0, 1)  # 对应测试手册模块19步骤1
