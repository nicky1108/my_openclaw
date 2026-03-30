---
name: browser
description: |
  浏览器自动化工具，基于 Playwright Chromium。
  Use when: 需要访问网页、抓取内容、截图、填写表单、自动化 Web 操作。
  NOT for: 需要持久 cookie 会话的复杂登录流程（建议配合 cookies 参数使用）。
license: internal
allowed-tools:
  - browser_open
  - browser_click
  - browser_fill
  - browser_screenshot
  - browser_get_text
  - browser_close
---

## Browser 工具使用说明

提供 6 个浏览器自动化工具，底层使用 Playwright Chromium（无头模式）。

### 工具列表

| 工具名 | 功能 | 关键参数 |
|--------|------|---------|
| `browser_open` | 打开网页 | `url`（必填）, `page_id` |
| `browser_click` | 点击元素 | `selector`（必填）, `page_id` |
| `browser_fill` | 填写输入框 | `selector`（必填）, `text`（必填）, `page_id` |
| `browser_screenshot` | 截图 | `page_id`, `full_page`, `save_path` |
| `browser_get_text` | 提取文本 | `page_id`, `selector` |
| `browser_close` | 关闭 Tab | `page_id`（传 `"all"` 关闭全部） |

### 典型流程

```
1. browser_open(url="https://...")      # 打开页面
2. browser_get_text()                   # 读取内容
3. browser_screenshot()                 # 可选：截图确认
4. browser_close()                      # 完成后关闭
```

### 自动资源管理

- **懒启动**：Chromium 在首次调用时才启动，不调用不占资源
- **idle 自动关闭**：10 分钟无操作自动关闭浏览器
- **多 Tab**：通过不同 `page_id` 可同时维护多个独立页面

### 选择器说明

- CSS 选择器：`button.submit`、`input[name=q]`、`#login-btn`
- Playwright text 选择器：`text=登录`、`text=Submit`
