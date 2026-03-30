"""
skills/browser/tools.py — Browser Skill 工具入口（Step 73）

从 tools/browser/browser_tool.py 导入核心实现，
按 SkillLoader 约定导出 SKILL_HANDLERS 和 SKILL_TOOL_SCHEMAS。
"""

import sys
import os

# 确保项目根目录在 sys.path 中，使 tools.browser 可正常 import
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from tools.browser.browser_tool import SKILL_HANDLERS, SKILL_TOOL_SCHEMAS  # noqa: F401

__all__ = ["SKILL_HANDLERS", "SKILL_TOOL_SCHEMAS"]
