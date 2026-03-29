// SetupWizard.tsx — 首次使用安装向导
// Upgrade45B：当 api_key 未配置时，引导用户完成初始设置
// 支持：填写 API Key → 保存配置 → 刷新进入主界面

import { useState } from "react";                    // React 状态管理 Hook

// 组件 Props 接口
interface Props {
  onComplete: () => void;                             // 配置完成后的回调（通知父组件刷新状态）
}

// 安装向导主组件
export default function SetupWizard({ onComplete }: Props) {
  const [apiKey, setApiKey] = useState("");           // 用户输入的 API Key
  const [saving, setSaving] = useState(false);        // 保存中状态（防止重复提交）
  const [error, setError] = useState<string | null>(null);  // 错误消息

  // 保存配置到后端
  async function handleSave() {
    if (!apiKey.trim()) {
      setError("请填写 API Key");                     // 空值校验
      return;
    }
    setSaving(true);                                  // 进入保存状态
    setError(null);                                   // 清除之前的错误

    try {
      const res = await fetch("/api/setup/save", {    // 调用后端保存接口
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: apiKey }),     // 发送 API Key
      });
      const result = await res.json();                // 解析响应

      if (result.success) {
        onComplete();                                 // 配置保存成功，通知父组件
      } else {
        setError(result.error || "保存失败");           // 显示后端返回的错误
      }
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "未知错误";  // 安全提取错误信息
      setError(`请求失败: ${msg}`);                    // 网络错误
    } finally {
      setSaving(false);                               // 结束保存状态
    }
  }

  return (
    <div style={styles.container}>
      <div style={styles.card}>
        {/* 标题区 */}
        <div style={styles.titleArea}>
          <div style={{ fontSize: "48px" }}>{"\u{1F916}"}</div>
          <h1 style={styles.title}>欢迎使用 my_openclaw</h1>
          <p style={styles.subtitle}>完成初始配置后即可开始使用</p>
        </div>

        {/* 配置表单 */}
        <div style={styles.form}>
          {/* API Key 输入框 */}
          <div>
            <label style={styles.label}>
              API Key <span style={{ color: "#ef4444" }}>*</span>
            </label>
            <input
              type="password"
              style={styles.input}
              placeholder="sk-..."
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}   // 更新输入值
              onKeyDown={(e) => e.key === "Enter" && handleSave()}  // 回车提交
            />
            <p style={styles.hint}>
              在 LLM 提供商（如 OpenAI、Anthropic 等）控制台获取
            </p>
          </div>

          {/* 错误提示 */}
          {error && (
            <div style={styles.errorBox}>{error}</div>
          )}

          {/* 保存按钮 */}
          <button
            style={{
              ...styles.saveBtn,
              opacity: saving ? 0.5 : 1,              // 保存中降低透明度
            }}
            onClick={handleSave}
            disabled={saving}                           // 保存中禁用按钮
          >
            {saving ? "保存中..." : "完成配置，开始使用"}
          </button>
        </div>

        {/* 帮助提示 */}
        <p style={styles.helpText}>
          也可以在 config.json 或 .env 文件中手动配置
        </p>
      </div>
    </div>
  );
}

// 内联样式定义（保持组件独立，不依赖外部 CSS 框架）
const styles: Record<string, React.CSSProperties> = {
  container: {
    minHeight: "100vh",                              // 全屏高度
    backgroundColor: "#f9fafb",                      // 浅灰背景
    display: "flex",                                 // 弹性布局
    alignItems: "center",                            // 垂直居中
    justifyContent: "center",                        // 水平居中
    padding: "16px",                                 // 内边距
  },
  card: {
    backgroundColor: "#ffffff",                      // 白色卡片
    borderRadius: "12px",                            // 圆角
    boxShadow: "0 4px 24px rgba(0,0,0,0.08)",       // 阴影
    padding: "40px",                                 // 内边距
    maxWidth: "420px",                               // 最大宽度
    width: "100%",                                   // 自适应宽度
  },
  titleArea: {
    textAlign: "center" as const,                    // 标题居中
    marginBottom: "24px",                            // 下边距
  },
  title: {
    fontSize: "22px",                                // 标题字号
    fontWeight: "bold",                              // 粗体
    color: "#1f2937",                                // 深色文字
    margin: "8px 0 4px 0",                           // 上下间距
  },
  subtitle: {
    fontSize: "14px",                                // 副标题字号
    color: "#6b7280",                                // 灰色文字
  },
  form: {
    display: "flex",                                 // 弹性布局
    flexDirection: "column" as const,                // 垂直排列
    gap: "16px",                                     // 子元素间距
  },
  label: {
    display: "block",                                // 块级显示
    fontSize: "14px",                                // 字号
    fontWeight: "500" as const,                      // 中等粗体
    marginBottom: "6px",                             // 下边距
    color: "#374151",                                // 深灰色文字
  },
  input: {
    width: "100%",                                   // 全宽
    border: "1px solid #d1d5db",                     // 浅灰边框
    borderRadius: "8px",                             // 圆角
    padding: "10px 12px",                            // 内边距
    fontFamily: "monospace",                         // 等宽字体
    fontSize: "14px",                                // 字号
    boxSizing: "border-box" as const,                // 边框盒模型
  },
  hint: {
    fontSize: "12px",                                // 提示字号
    color: "#9ca3af",                                // 浅灰色
    marginTop: "4px",                                // 上间距
  },
  errorBox: {
    backgroundColor: "#fef2f2",                      // 浅红背景
    color: "#dc2626",                                // 红色文字
    borderRadius: "8px",                             // 圆角
    padding: "10px 12px",                            // 内边距
    fontSize: "13px",                                // 字号
  },
  saveBtn: {
    width: "100%",                                   // 全宽
    backgroundColor: "#3b82f6",                      // 蓝色背景
    color: "#ffffff",                                // 白色文字
    border: "none",                                  // 无边框
    borderRadius: "8px",                             // 圆角
    padding: "12px 16px",                            // 内边距
    fontSize: "14px",                                // 字号
    fontWeight: "600" as const,                      // 粗体
    cursor: "pointer",                               // 手型指针
  },
  helpText: {
    textAlign: "center" as const,                    // 居中
    fontSize: "12px",                                // 字号
    color: "#9ca3af",                                // 浅灰色
    marginTop: "16px",                               // 上间距
  },
};
