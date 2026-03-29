// ChannelSettings.tsx — Channel 渠道配置页
// Upgrade43D：展示所有支持的渠道，点击配置卡片展开参数填写表单，保存后热重载生效

import { useEffect, useState } from "react";              // React hooks
import { fetchChannelsConfig, saveChannelConfig } from "../api/gateway";

// 渠道定义：每个渠道需要的字段配置
interface FieldDef {
  key: string;    // 字段 key（对应 config.json 中的字段名）
  label: string;  // 前端显示的标签
  required: boolean;
  isSecret: boolean; // 是否是敏感字段（显示为 password input）
  placeholder?: string;
}

// 各渠道的字段定义（驱动表单渲染）
const CHANNEL_DEFS: Record<string, { name: string; emoji: string; fields: FieldDef[] }> = {
  wechat: {
    name: "微信",
    emoji: "💬",
    fields: [
      { key: "app_id", label: "AppID", required: true, isSecret: false, placeholder: "微信公众号 AppID" },
      { key: "app_secret", label: "AppSecret", required: true, isSecret: true, placeholder: "微信公众号 AppSecret" },
      { key: "token", label: "Token", required: true, isSecret: true, placeholder: "服务器配置中的 Token" },
      { key: "encoding_aes_key", label: "EncodingAESKey", required: false, isSecret: true, placeholder: "消息加解密 Key（可选）" },
    ],
  },
  feishu: {
    name: "飞书",
    emoji: "🦅",
    fields: [
      { key: "app_id", label: "App ID", required: true, isSecret: false, placeholder: "飞书应用的 App ID" },
      { key: "app_secret", label: "App Secret", required: true, isSecret: true, placeholder: "飞书应用的 App Secret" },
      { key: "verification_token", label: "Verification Token", required: false, isSecret: true, placeholder: "事件订阅验证 Token（可选）" },
      { key: "encrypt_key", label: "Encrypt Key", required: false, isSecret: true, placeholder: "消息加密 Key（可选）" },
    ],
  },
  dingtalk: {
    name: "钉钉",
    emoji: "📎",
    fields: [
      { key: "app_key", label: "AppKey", required: true, isSecret: false, placeholder: "钉钉应用 AppKey" },
      { key: "app_secret", label: "AppSecret", required: true, isSecret: true, placeholder: "钉钉应用 AppSecret" },
      { key: "agent_id", label: "AgentID", required: true, isSecret: false, placeholder: "钉钉应用 AgentID" },
    ],
  },
  qq_bot: {
    name: "QQ Bot",
    emoji: "🐧",
    fields: [
      { key: "app_id", label: "AppID", required: true, isSecret: false, placeholder: "QQ 机器人 AppID" },
      { key: "app_token", label: "AppToken", required: true, isSecret: true, placeholder: "QQ 机器人 Token" },
    ],
  },
  telegram: {
    name: "Telegram",
    emoji: "✈️",
    fields: [
      { key: "bot_token", label: "Bot Token", required: true, isSecret: true, placeholder: "从 @BotFather 获取的 Token" },
    ],
  },
};

export default function ChannelSettings() {
  // 所有渠道的配置（从后端加载）
  const [channelsConfig, setChannelsConfig] = useState<Record<string, Record<string, string>>>({});
  // 当前展开/正在编辑的渠道（null = 无）
  const [editingChannel, setEditingChannel] = useState<string | null>(null);
  // 正在编辑的表单数据
  const [formData, setFormData] = useState<Record<string, string>>({});
  // 保存状态
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState("");
  const [loading, setLoading] = useState(true);

  // 加载所有渠道配置
  useEffect(() => {
    loadChannels();
  }, []);

  async function loadChannels() {
    setLoading(true);
    try {
      const res = await fetchChannelsConfig();
      setChannelsConfig(res.channels || {});
    } catch (e) {
      showToast("加载渠道配置失败");
    } finally {
      setLoading(false);
    }
  }

  // 点击"配置"卡片，打开对应渠道的表单
  function openEdit(channelKey: string) {
    // 用已有配置初始化表单（或空白）
    setFormData({ ...(channelsConfig[channelKey] || {}) });
    setEditingChannel(channelKey);
  }

  // 保存渠道配置
  async function handleSave() {
    if (!editingChannel) return;
    setSaving(true);
    try {
      await saveChannelConfig(editingChannel, formData);
      // 更新本地 channelsConfig（脱敏显示由后端维护，这里直接用表单数据作为展示用）
      setChannelsConfig((prev) => ({ ...prev, [editingChannel]: formData }));
      setEditingChannel(null);
      showToast("保存成功，渠道已热重载");
    } catch (e) {
      showToast("保存失败");
    } finally {
      setSaving(false);
    }
  }

  // 判断某渠道是否已配置（至少有一个字段有值）
  function isConfigured(channelKey: string): boolean {
    const conf = channelsConfig[channelKey];
    return !!conf && Object.values(conf).some((v) => v && v !== "****");
  }

  function showToast(msg: string) {
    setToast(msg);
    setTimeout(() => setToast(""), 3000);
  }

  if (loading) return <div style={styles.loading}>加载中...</div>;

  return (
    <div style={styles.container}>
      {/* 页面标题 */}
      <h1 style={styles.title}>📡 渠道配置</h1>
      <p style={styles.subtitle}>填写渠道参数，保存后立即生效（无需重启服务）</p>

      {/* 渠道卡片网格 */}
      <div style={styles.channelGrid}>
        {Object.entries(CHANNEL_DEFS).map(([channelKey, def]) => {
          const configured = isConfigured(channelKey);
          return (
            <div
              key={channelKey}
              style={{
                ...styles.channelCard,
                ...(configured ? styles.configuredCard : {}),
              }}
            >
              {/* 渠道名和状态 */}
              <div style={styles.cardHeader}>
                <span style={styles.emoji}>{def.emoji}</span>
                <span style={styles.channelName}>{def.name}</span>
              </div>
              <div style={{
                ...styles.status,
                ...(configured ? styles.statusEnabled : styles.statusDisabled)
              }}>
                {configured ? "✅ 已启用" : "● 未配置"}
              </div>
              {/* 配置按钮 */}
              <button
                style={styles.configButton}
                onClick={() => openEdit(channelKey)}
              >
                {configured ? "编辑" : "配置"}
              </button>
            </div>
          );
        })}
      </div>

      {/* 渠道配置表单（弹层） */}
      {editingChannel && (
        <div style={styles.modalOverlay}>
          <div style={styles.modal}>
            {/* 标题 */}
            <div style={styles.modalHeader}>
              <span style={styles.modalEmoji}>{CHANNEL_DEFS[editingChannel].emoji}</span>
              <h2 style={styles.modalTitle}>{CHANNEL_DEFS[editingChannel].name} 配置</h2>
            </div>

            {/* 字段表单（根据 CHANNEL_DEFS 动态渲染） */}
            {CHANNEL_DEFS[editingChannel].fields.map((field) => (
              <div key={field.key} style={styles.formField}>
                <label style={styles.fieldLabel}>
                  {field.label} {field.required && <span style={styles.required}>*</span>}
                </label>
                <input
                  type={field.isSecret ? "password" : "text"}
                  style={styles.input}
                  placeholder={field.placeholder}
                  value={formData[field.key] || ""}
                  onChange={(e) => setFormData((prev) => ({ ...prev, [field.key]: e.target.value }))}
                />
              </div>
            ))}

            {/* Webhook URL 提示（只读，供用户复制到渠道开发者后台） */}
            <div style={styles.webhookHint}>
              <div style={styles.hintTitle}>Webhook 回调地址（填入渠道后台）</div>
              <div style={styles.webhookUrl}>
                {`{gateway_base_url}/channels/${editingChannel}/webhook`}
              </div>
              <div style={styles.hintText}>请将 gateway_base_url 替换为你的 Gateway 公网地址</div>
            </div>

            {/* 操作按钮 */}
            <div style={styles.modalActions}>
              <button
                style={{
                  ...styles.modalButton,
                  ...(saving ? styles.saveButtonDisabled : styles.saveButton)
                }}
                onClick={handleSave}
                disabled={saving}
              >
                {saving ? "保存中..." : "保存"}
              </button>
              <button
                style={{...styles.modalButton, ...styles.cancelButton}}
                onClick={() => setEditingChannel(null)}
              >
                取消
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Toast 提示 */}
      {toast && (
        <div style={styles.toast}>
          {toast}
        </div>
      )}
    </div>
  );
}

// 内联样式定义
const styles: Record<string, React.CSSProperties> = {
  container: {
    padding: "24px",
    maxWidth: "800px",
    margin: "0 auto",
  },
  title: {
    fontSize: "24px",
    fontWeight: "bold",
    margin: "0 0 8px 0",
  },
  subtitle: {
    fontSize: "14px",
    color: "#6b7280",
    margin: "0 0 24px 0",
  },
  channelGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))",
    gap: "16px",
  },
  channelCard: {
    border: "1px solid #e5e7eb",
    borderRadius: "12px",
    padding: "16px",
    backgroundColor: "#ffffff",
    display: "flex",
    flexDirection: "column",
    gap: "8px",
  },
  configuredCard: {
    borderColor: "#10b981",
    backgroundColor: "#f0fdf4",
  },
  cardHeader: {
    display: "flex",
    alignItems: "center",
    gap: "8px",
  },
  emoji: {
    fontSize: "24px",
  },
  channelName: {
    fontSize: "16px",
    fontWeight: "600",
    color: "#1f2937",
  },
  status: {
    fontSize: "12px",
  },
  statusEnabled: {
    color: "#10b981",
  },
  statusDisabled: {
    color: "#9ca3af",
  },
  configButton: {
    marginTop: "8px",
    padding: "8px 12px",
    fontSize: "13px",
    border: "1px solid #d1d5db",
    borderRadius: "6px",
    backgroundColor: "#ffffff",
    color: "#4b5563",
    cursor: "pointer",
    alignSelf: "flex-start",
  },
  modalOverlay: {
    position: "fixed",
    inset: 0,
    backgroundColor: "rgba(0, 0, 0, 0.3)",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    zIndex: 50,
  },
  modal: {
    backgroundColor: "#ffffff",
    borderRadius: "12px",
    padding: "24px",
    width: "384px",
    boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1)",
    maxHeight: "90vh",
    overflowY: "auto",
  },
  modalHeader: {
    display: "flex",
    alignItems: "center",
    gap: "8px",
    marginBottom: "20px",
  },
  modalEmoji: {
    fontSize: "24px",
  },
  modalTitle: {
    fontSize: "18px",
    fontWeight: "600",
    margin: 0,
  },
  formField: {
    marginBottom: "16px",
  },
  fieldLabel: {
    display: "block",
    fontSize: "14px",
    color: "#4b5563",
    marginBottom: "6px",
  },
  required: {
    color: "#ef4444",
  },
  input: {
    width: "100%",
    padding: "10px 12px",
    fontSize: "14px",
    border: "1px solid #d1d5db",
    borderRadius: "6px",
    boxSizing: "border-box",
  },
  webhookHint: {
    backgroundColor: "#f9fafb",
    borderRadius: "8px",
    padding: "12px",
    fontSize: "12px",
    color: "#6b7280",
    marginBottom: "16px",
  },
  hintTitle: {
    fontWeight: "600",
    color: "#4b5563",
    marginBottom: "8px",
  },
  webhookUrl: {
    fontFamily: "monospace",
    fontSize: "11px",
    color: "#1f2937",
    backgroundColor: "#f3f4f6",
    padding: "8px",
    borderRadius: "4px",
    marginBottom: "4px",
    wordBreak: "break-all",
  },
  hintText: {
    fontSize: "11px",
  },
  modalActions: {
    display: "flex",
    gap: "12px",
    paddingTop: "16px",
  },
  modalButton: {
    flex: 1,
    padding: "10px",
    fontSize: "14px",
    borderRadius: "6px",
    border: "none",
    cursor: "pointer",
    fontWeight: "500",
  },
  saveButton: {
    backgroundColor: "#3b82f6",
    color: "#ffffff",
  },
  saveButtonDisabled: {
    backgroundColor: "#9ca3af",
    color: "#ffffff",
    cursor: "not-allowed",
  },
  cancelButton: {
    backgroundColor: "#f3f4f6",
    color: "#4b5563",
  },
  toast: {
    position: "fixed",
    bottom: "24px",
    left: "50%",
    transform: "translateX(-50%)",
    backgroundColor: "#1f2937",
    color: "#ffffff",
    padding: "12px 20px",
    borderRadius: "9999px",
    fontSize: "14px",
    boxShadow: "0 10px 15px -3px rgba(0, 0, 0, 0.1)",
    zIndex: 100,
  },
  loading: {
    padding: "24px",
    color: "#6b7280",
    textAlign: "center",
  },
};
