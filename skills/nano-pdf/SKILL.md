---
name: nano-pdf
description: "PDF 文件操作工具。读取、提取文本、合并、拆分 PDF 文件。需要安装 PyMuPDF (fitz)。"
---

# nano-pdf Skill

PDF 文件处理工具集。

## 前置要求

安装依赖：`pip install pymupdf`

## 可用工具

| 工具 | 说明 |
|------|------|
| pdf_read | 读取 PDF 并提取文本 |
| pdf_info | 获取 PDF 元信息 |
| pdf_extract_pages | 提取指定页面 |
| pdf_merge | 合并多个 PDF |
| pdf_split | 拆分 PDF 为单页 |
| pdf_search | 在 PDF 中搜索文本 |

## 使用示例

```
# 读取 PDF 内容
pdf_read file="document.pdf"

# 提取指定页面
pdf_extract_pages file="doc.pdf" pages="1-5"

# 合并 PDF
pdf_merge files=["a.pdf", "b.pdf"] output="merged.pdf"

# 搜索文本
pdf_search file="doc.pdf" query="关键词"
```
