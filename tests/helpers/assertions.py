"""
自定义断言工具函数，提高测试可读性。
"""
import json
import math
from typing import Any


def assert_tool_called(response: dict, tool_name: str, msg: str = ""):
    """断言响应中包含指定工具的调用记录。"""
    tool_calls = response.get("tool_calls", [])
    names = [tc.get("name", tc.get("tool_name", "")) for tc in tool_calls]
    assert tool_name in names, (
        f"{msg}\n期望工具调用 '{tool_name}'，实际调用了：{names}"
    )


def assert_text_contains(response: dict, keywords: list, msg: str = ""):
    """断言响应文字包含所有指定关键词。"""
    content = response.get("content", response.get("text", response.get("reply", "")))
    for kw in keywords:
        assert kw in content, (
            f"{msg}\n期望回复包含 '{kw}'，实际回复：{content[:200]}"
        )


def assert_valid_jsonl_line(line: str, required_fields: list = None, msg: str = ""):
    """断言一行字符串是合法的 JSON，且包含必要字段。"""
    try:
        data = json.loads(line.strip())
    except json.JSONDecodeError as e:
        raise AssertionError(
            f"{msg}\nJSONL 解析失败：{e}\n原始行：{line}"
        ) from e
    if required_fields:
        for field in required_fields:
            assert field in data, (
                f"{msg}\n期望 JSON 包含字段 '{field}'，实际字段：{list(data.keys())}"
            )
    return data


def assert_api_success(response, msg: str = ""):
    """断言 HTTP 响应状态码为 2xx。"""
    assert response.status_code < 300, (
        f"{msg}\nHTTP 请求失败 {response.status_code}：{response.text[:200]}"
    )


def assert_no_nan_or_undefined(data: Any, path: str = "root"):
    """递归检查 dict/list 中没有 NaN、undefined、None 类占位符。"""
    if isinstance(data, dict):
        for k, v in data.items():
            assert_no_nan_or_undefined(v, path=f"{path}.{k}")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            assert_no_nan_or_undefined(v, path=f"{path}[{i}]")
    elif isinstance(data, float):
        assert not math.isnan(data), f"{path} 的值是 NaN"
    elif isinstance(data, str):
        assert data not in ("undefined", "NaN", "null"), (
            f"{path} 的值是无效占位符：'{data}'"
        )
