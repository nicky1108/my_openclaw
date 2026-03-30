"""
问题记录器：测试失败时自动记录到 ISSUES.md，不现场修改主框架代码。
"""
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional
import pytest

# ISSUES.md 默认路径（相对于项目根目录）
_DEFAULT_ISSUES_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "tests", "ISSUES.md"
)


class IssueRecorder:
    """记录测试失败的类，收集信息写入 ISSUES.md。"""

    def __init__(
        self,
        issues_path: str = _DEFAULT_ISSUES_PATH,
        template_path: str = None,
    ):
        self.issues_path = Path(issues_path)
        # 截图目录
        self.screenshots_dir = self.issues_path.parent / "screenshots"
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        # 初始化 ISSUES.md（如不存在）
        if not self.issues_path.exists():
            self._init_issues_file()

    def _init_issues_file(self):
        """初始化空的 ISSUES.md。"""
        self.issues_path.parent.mkdir(parents=True, exist_ok=True)
        content = (
            "# my_openclaw 自动化测试问题追踪\n\n"
            f"> 更新日期：{datetime.now().strftime('%Y-%m-%d')}\n"
            "> 总问题数：0（待修复）/ 0（已修复）\n\n"
            "---\n\n"
        )
        self.issues_path.write_text(content, encoding="utf-8")

    def generate_issue_id(self) -> str:
        """生成唯一的问题 ID：ISSUE-YYYYMMDD-XXX。"""
        date_str = datetime.now().strftime("%Y%m%d")
        if not self.issues_path.exists():
            return f"ISSUE-{date_str}-001"
        content = self.issues_path.read_text(encoding="utf-8")
        matches = re.findall(rf"ISSUE-{date_str}-(\d{{3}})", content)
        next_num = (max(int(m) for m in matches) + 1) if matches else 1
        return f"ISSUE-{date_str}-{next_num:03d}"

    def record_failed_test(
        self,
        test_name: str,
        test_file: str,
        error_type: str,
        error_msg: str,
        screenshot_path: Optional[str] = None,
        log_snippet: Optional[str] = None,
        severity: str = "Medium",
        category: str = "API",
        status: str = "待确认",
    ) -> str:
        """
        记录失败的测试，格式化写入 ISSUES.md。

        返回 issue_id（如 ISSUE-20260330-001）。
        """
        issue_id = self.generate_issue_id()
        timestamp = datetime.now().isoformat()

        entry = (
            f"\n## {issue_id} - {test_name}\n"
            f"- **测试文件**：`{test_file}`\n"
            f"- **发现时间**：{timestamp}\n"
            f"- **测试命令**：`pytest {test_file} -v --tb=short`\n"
            f"- **严重程度**：[{severity}]\n"
            f"- **问题类别**：[{category}]\n"
            f"- **状态**：**[{status}]**\n\n"
            f"### 错误详情\n"
            f"- **错误类型**：{error_type}\n"
            f"- **错误消息**：\n```\n{error_msg}\n```\n"
        )
        if screenshot_path:
            entry += f"- **截图**：`{screenshot_path}`\n"
        if log_snippet:
            entry += f"- **日志片段**：\n```\n{log_snippet}\n```\n"
        entry += "\n---\n"

        with open(self.issues_path, "a", encoding="utf-8") as f:
            f.write(entry)

        return issue_id

    def update_issue_status(
        self, issue_id: str, status: str, fix_description: Optional[str] = None
    ):
        """更新问题状态（如 '待确认' → '已修复'）。"""
        if not self.issues_path.exists():
            return
        content = self.issues_path.read_text(encoding="utf-8")
        # 替换状态行
        old_pattern = rf"(## {re.escape(issue_id)}.*?- \*\*状态\*\*：\*\*\[)[^\]]+(\]\*\*)"
        def replacer(m):
            result = m.group(1) + status + m.group(2)
            if status == "已修复" and fix_description:
                ts = datetime.now().isoformat()
                result += f"\n- **修复时间**：{ts}\n- **修复描述**：{fix_description}"
            return result
        new_content = re.sub(old_pattern, replacer, content, flags=re.DOTALL)
        self.issues_path.write_text(new_content, encoding="utf-8")


# ─── Pytest Hook：测试会话结束后自动收集失败用例 ──────────────────────────────
_session_failed: list = []


def pytest_runtest_logreport(report):
    """每次测试报告生成时记录失败信息。"""
    if report.when == "call" and report.failed:
        _session_failed.append({
            "name": report.nodeid.split("::")[-1],
            "file": report.nodeid.split("::")[0],
            "error": str(report.longrepr)[:2000] if report.longrepr else "Unknown error",
        })


def pytest_sessionfinish(session, exitstatus):
    """测试会话结束时，将失败用例写入 ISSUES.md。"""
    if not _session_failed:
        return
    recorder = IssueRecorder()
    print(f"\n⚠️  本次测试发现 {len(_session_failed)} 个失败用例，已记录到 {recorder.issues_path}")
    for ft in _session_failed:
        recorder.record_failed_test(
            test_name=ft["name"],
            test_file=ft["file"],
            error_type="AssertionError",
            error_msg=ft["error"],
            status="待确认",
        )
