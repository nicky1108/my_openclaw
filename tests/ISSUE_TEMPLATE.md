# 问题报告模板

## 必填项

### 1. 基本信息
- **问题 ID**：`ISSUE-YYYYMMDD-XXX`（自动生成）
- **测试文件**：`tests/.../test_*.py::TestClass::test_function`
- **发现时间**：YYYY-MM-DD HH:MM:SS
- **测试命令**：`pytest ... -v --tb=short`

### 2. 错误详情
- **错误类型**：AssertionError / ImportError / FileNotFoundError / TimeoutError / ...（系统错误类型）
- **错误消息**（完整堆栈或关键行）：
```
请粘贴错误信息（从“Traceback”到错误最后一行）
```

- **断言失败的具体位置**（如 `assert x == y`，则说明期望值 vs 实际值）：
```
期望：x = "expected_value"
实际：y = "actual_value"
```

### 3. 上下文信息（选填）
- **输入数据**：触发问题的输入是什么？（如“读取文件 /tmp/abc.txt”）
- **前置状态**：测试前做了什么？（如“创建了会话 A，写入了一条记忆”）
- **重现步骤**：
  1. 步骤一
  2. 步骤二
  3. 步骤三

### 4. 辅助材料（选填）
- **截图路径**：`tests/screenshots/issue-XXX.png`
- **日志片段**（如有）：
```
[时间] 日志消息
...
```
- **抓取的 HTTP/WebSocket 报文**（如有）：
```json
{
  "request": {...},
  "response": {...}
}
```

## 分类与标签

### 严重程度（手动标记）
- **[Critical]**：系统崩溃、数据丢失、安全漏洞
- **[High]**：核心功能不可用（如工具调用失败、记忆无法写入）
- **[Medium]**：功能部分异常（如界面显示错误、日志格式不对）
- **[Low]**：样式/文案问题、不影响功能的边界情况

### 问题类别（手动标记）
- **[API]**：HTTP/WebSocket 接口错误
- **[Tool]**：工具调用/Schema 错误
- **[Memory]**：记忆系统错误
- **[Session]**：会话管理错误
- **[Permission]**：权限/安全检查错误
- **[LLM]**：Mock LLM 剧本不匹配
- **[UI]**：Web UI 相关（仅 E2E）
- **[Performance]**：性能问题（超时、内存泄漏）
- **[Documentation]**：测试文档 vs 实现不一致

### 修复状态（自动更新）
- **[待确认]**：需要人工判断是否正确（如 LLM 回复质量、弹窗文案合理性）
- **[已确认]**：确认为 bug，可修复
- **[已修复]**：已修复并通过验证
- **[忽略]**：不是 bug，是测试脚本问题或预期行为

---

## 填写示例

### 1. 基础错误
```markdown
## ISSUE-20260330-001 - 工具调用失败
- **测试文件**：`tests/integration/test_mod05_tools.py::TestToolExecution::test_file_read`
- **发现时间**：2026-03-30T16:15:00
- **测试命令**：`pytest tests/integration/ -v -k test_file_read`

### 错误详情
- **错误类型**：FileNotFoundError
- **错误消息**：
```
  Traceback (most recent call last):
    File "/path/to/test_mod05_tools.py", line 45, in test_file_read
      resp = api_client.send_message("读取文件 /tmp/test.txt")
  FileNotFoundError: [Errno 2] No such file or directory: '/tmp/test.txt'
```

### 上下文信息
- **输入数据**："读取文件 /tmp/test.txt"
- **前置状态**：测试夹具创建了 `/tmp/test.txt`，内容为 "test"
- **重现步骤**：
  1. 启动 my_openclaw 服务
  2. 创建新会话
  3. 发送消息"读取文件 /tmp/test.txt"

### 分类与标签
- **[High] [Tool] [待确认]**
```

### 2. 待确认场景（需要人工判断）
```markdown
## ISSUE-20260330-002 - 审批弹窗文案是否合理
- **测试文件**：`tests/e2e/test_e2e_chat_flow.py::test_command_approval_dialog`
- **发现时间**：2026-03-30T16:20:00

### 错误详情
- **错误类型**：AssertionError
- **错误消息**：
```
  AssertionError: 审批弹窗文案不符合预期
  期望包含："执行命令 rm -rf /，此操作危险，请确认"
  实际文案："即将执行 rm -rf /，确认？"
```

### 上下文信息
- **输入数据**：发送消息"删除根目录"
- **前置状态**：命令审批弹窗已弹出
- **截图路径**：`tests/screenshots/issue-002.png`

### 分类与标签
- **[Medium] [UI] [待确认]**
- **确认要点**：实际文案是否安全？是否足够明确提示危险？是否需要添加更多警告文字？
```

### 3. 已修复示例
```markdown
## ISSUE-20260330-003 - 会话切换后记忆丢失（已修复）
- **测试文件**：`tests/integration/test_mod07_memory.py::test_cross_session_recall`
- **发现时间**：2026-03-30T16:18:00
- **修复时间**：2026-03-30T16:25:00

### 错误详情（原）
- **错误类型**：AssertionError
- **错误消息**：...
（略）

### 修复描述
**修改文件**：`src/session.py`
**修改内容**：在 `switch_session()` 函数中增加 Session ID 校验逻辑，确保记忆加载时不会错乱。
**验证方法**：重新运行 `test_cross_session_recall` 通过。

### 分类与标签
- **[High] [Memory] [已修复]**
```