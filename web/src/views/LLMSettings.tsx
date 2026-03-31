// LLMSettings.tsx — LLM 模型管理页
// Upgrade43D：查看所有已配置模型、一键切换主模型、添加新模型、测试连通性

import { useEffect, useState } from "react";              // React hooks
import { fetchLLMConfig, saveLLMConfig, setPrimaryModel, testLLMModel } from "../api/gateway";

// 单个模型配置的数据结构
interface LLMModel {
  id: string;           // 模型唯一标识（如 "primary"、"fallback_0"）
  provider: string;     // 提供商（如 "openai"、"anthropic"）
  model_name: string;   // 真实模型名
  api_key: string;      // API Key（已脱敏显示）
  base_url?: string;    // 自定义 Base URL（可选）
}

export default function LLMSettings() {
  // 当前 LLM 配置
  const [llmConfig, setLlmConfig] = useState<{ 
    primary_model: string; 
    fallback_model: string; 
    models: LLMModel[] 
  }>({
    primary_model: "",
    fallback_model: "",
    models: [],
  });
  
  const [loading, setLoading] = useState(true);
  
  // 测试状态：{model_id: {testing, ok, duration_ms, error}}
  const [testResults, setTestResults] = useState<Record<string, { 
    testing?: boolean; 
    ok?: boolean; 
    duration_ms?: number; 
    error?: string 
  }>>({});
  
  // 是否显示添加模型表单
  const [showAddForm, setShowAddForm] = useState(false);
  
  // 新模型表单数据
  const [newModel, setNewModel] = useState<LLMModel>({ 
    id: "", 
    provider: "openai", 
    model_name: "", 
    api_key: "", 
    base_url: "" 
  });
  
  // 操作提示
  const [toast, setToast] = useState("");

  // API Key 编辑状态
  const [editingKeyId, setEditingKeyId] = useState<string | null>(null);
  const [editingKeyValue, setEditingKeyValue] = useState("");

  // 加载 LLM 配置
  useEffect(() => {
    loadConfig();
  }, []);

  async function loadConfig() {
    setLoading(true);
    try {
      const res = await fetchLLMConfig();
      setLlmConfig(res.llm || { primary_model: "", fallback_model: "", models: [] });
    } catch (e) {
      showToast("加载配置失败");
    } finally {
      setLoading(false);
    }
  }

  // 切换主模型
  async function handleSetPrimary(model_id: string) {
    try {
      await setPrimaryModel(model_id);
      // 重新拉取配置，确保前后端数据一致（模型 id 和位置都会变）
      await loadConfig();
      showToast(`主模型已切换`);
    } catch (e) {
      showToast("切换主模型失败");
    }
  }

  // 测试某个模型的连通性
  async function handleTest(model_id: string) {
    setTestResults((prev) => ({ ...prev, [model_id]: { testing: true } }));
    try {
      const res = await testLLMModel(model_id);
      setTestResults((prev) => ({ ...prev, [model_id]: res }));
    } catch (e) {
      setTestResults((prev) => ({ 
        ...prev, 
        [model_id]: { ok: false, error: String(e) } 
      }));
    }
  }

  // 删除某个模型（从列表中移除后保存）
  async function handleDelete(model_id: string) {
    const newModels = llmConfig.models.filter((m) => m.id !== model_id);
    const updated = { ...llmConfig, models: newModels };
    try {
      await saveLLMConfig(updated);
      setLlmConfig(updated);
      showToast(`模型 ${model_id} 已删除`);
    } catch (e) {
      showToast("删除失败");
    }
  }

  // 添加新模型
  async function handleAddModel() {
    if (!newModel.id || !newModel.model_name || !newModel.api_key) {
      showToast("ID、模型名、API Key 不能为空");
      return;
    }
    
    // 检查 ID 是否已存在
    if (llmConfig.models.some(m => m.id === newModel.id)) {
      showToast("模型 ID 已存在");
      return;
    }
    
    const updated = { ...llmConfig, models: [...llmConfig.models, newModel] };
    try {
      await saveLLMConfig(updated);
      setLlmConfig(updated);
      setShowAddForm(false);
      setNewModel({ id: "", provider: "openai", model_name: "", api_key: "", base_url: "" });
      showToast("模型添加成功");
    } catch (e) {
      showToast("添加失败");
    }
  }

  // 保存编辑后的 API Key
  async function handleSaveApiKey(model_id: string) {
    if (!editingKeyValue.trim()) {
      showToast("API Key 不能为空");
      return;
    }
    const updatedModels = llmConfig.models.map((m) =>
      m.id === model_id ? { ...m, api_key: editingKeyValue } : m
    );
    const updated = { ...llmConfig, models: updatedModels };
    try {
      await saveLLMConfig(updated);
      await loadConfig();
      setEditingKeyId(null);
      setEditingKeyValue("");
      showToast("API Key 已更新");
    } catch {
      showToast("更新失败");
    }
  }

  // 短暂显示 Toast 提示
  function showToast(msg: string) {
    setToast(msg);
    setTimeout(() => setToast(""), 3000);
  }

  if (loading) return <div style={styles.loading}>加载中...</div>;

  return (
    <div style={styles.container}>
      {/* 页面标题 */}
      <div style={styles.header}>
        <h1 style={styles.title}>🤖 LLM 模型管理</h1>
        <button
          style={styles.addButton}
          onClick={() => setShowAddForm(true)}
        >
          + 添加模型
        </button>
      </div>

      {/* 当前主模型提示 */}
      {llmConfig.primary_model && (
        <div style={styles.primaryHint}>
          主模型：<span style={styles.primaryModel}>{llmConfig.primary_model}</span>
          {llmConfig.fallback_model && (
            <span style={styles.fallbackHint}>
              备用模型：<span style={styles.fallbackModel}>{llmConfig.fallback_model}</span>
            </span>
          )}
        </div>
      )}

      {/* 模型卡片列表 */}
      <div style={styles.modelList}>
        {llmConfig.models.length === 0 && (
          <div style={styles.emptyHint}>还没有配置模型，点击"添加模型"开始</div>
        )}
        {llmConfig.models.map((model) => {
          const isPrimary = model.id === llmConfig.primary_model;
          const testResult = testResults[model.id];
          
          return (
            <div
              key={model.id}
              style={{
                ...styles.modelCard,
                ...(isPrimary ? styles.primaryCard : {}),
              }}
            >
              {/* 模型头部：ID + Provider + 主模型标签 */}
              <div style={styles.modelHeader}>
                <span style={styles.modelId}>{model.id}</span>
                <span style={styles.providerTag}>{model.provider}</span>
                {isPrimary && (
                  <span style={styles.primaryTag}>★ 主模型</span>
                )}
              </div>

              {/* 模型名和 Key */}
              <div style={styles.modelInfo}>
                模型：{model.model_name}
                <span style={styles.infoSeparator}> | </span>
                {editingKeyId === model.id ? (
                  <span style={styles.editKeyRow}>
                    Key：
                    <input
                      type="password"
                      style={styles.editKeyInput}
                      placeholder="输入新的 API Key"
                      value={editingKeyValue}
                      onChange={(e) => setEditingKeyValue(e.target.value)}
                      autoFocus
                    />
                    <button
                      style={{...styles.editKeyActionBtn, ...styles.editKeySaveBtn}}
                      onClick={() => handleSaveApiKey(model.id)}
                    >
                      保存
                    </button>
                    <button
                      style={{...styles.editKeyActionBtn, ...styles.editKeyCancelBtn}}
                      onClick={() => { setEditingKeyId(null); setEditingKeyValue(""); }}
                    >
                      取消
                    </button>
                  </span>
                ) : (
                  <span>
                    Key：{model.api_key || "未配置"}
                    <button
                      style={styles.editKeyBtn}
                      onClick={() => { setEditingKeyId(model.id); setEditingKeyValue(""); }}
                    >
                      编辑
                    </button>
                  </span>
                )}
                {model.base_url && (
                  <>
                    <span style={styles.infoSeparator}> | </span>
                    Base URL：{model.base_url}
                  </>
                )}
              </div>

              {/* 测试结果展示 */}
              {testResult && !testResult.testing && (
                <div style={{
                  ...styles.testResult,
                  ...(testResult.ok ? styles.testSuccess : styles.testError)
                }}>
                  {testResult.ok
                    ? `✅ 连通正常（${testResult.duration_ms}ms）`
                    : `❌ 失败：${testResult.error}`}
                </div>
              )}
              {testResult?.testing && (
                <div style={styles.testLoading}>测试中...</div>
              )}

              {/* 操作按钮 */}
              <div style={styles.actionButtons}>
                {!isPrimary && (
                  <button
                    style={{...styles.actionButton, ...styles.setPrimaryBtn}}
                    onClick={() => handleSetPrimary(model.id)}
                  >
                    设为主模型
                  </button>
                )}
                <button
                  style={{...styles.actionButton, ...styles.testBtn}}
                  onClick={() => handleTest(model.id)}
                  disabled={testResult?.testing}
                >
                  测试连通性
                </button>
                {!isPrimary && (
                  <button
                    style={{...styles.actionButton, ...styles.deleteBtn}}
                    onClick={() => handleDelete(model.id)}
                  >
                    删除
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* 添加模型表单（浮层） */}
      {showAddForm && (
        <div style={styles.modalOverlay}>
          <div style={styles.modal}>
            <h2 style={styles.modalTitle}>添加新模型</h2>
            
            {/* 表单字段 */}
            {[
              { label: "模型 ID *", key: "id", placeholder: "唯一标识，如 minimax_primary" },
              { label: "模型名 *", key: "model_name", placeholder: "如 MiniMax-M2.7" },
              { label: "API Key *", key: "api_key", placeholder: "sk-xxx...", type: "password" },
              { label: "Base URL", key: "base_url", placeholder: "可选，API 地址" },
            ].map(({ label, key, placeholder, type = "text" }) => (
              <div key={key} style={styles.formField}>
                <label style={styles.fieldLabel}>{label}</label>
                <input
                  type={type}
                  style={styles.input}
                  placeholder={placeholder}
                  value={(newModel as any)[key]}
                  onChange={(e) => setNewModel((prev) => ({ ...prev, [key]: e.target.value }))}
                />
              </div>
            ))}
            
            {/* Provider 选择 */}
            <div style={styles.formField}>
              <label style={styles.fieldLabel}>Provider</label>
              <select
                style={styles.select}
                value={newModel.provider}
                onChange={(e) => setNewModel((prev) => ({ ...prev, provider: e.target.value }))}
              >
                {["openai", "anthropic", "minimax", "siliconflow", "custom"].map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </div>
            
            <div style={styles.modalActions}>
              <button
                style={{...styles.modalButton, ...styles.saveBtn}}
                onClick={handleAddModel}
              >
                保存
              </button>
              <button
                style={{...styles.modalButton, ...styles.cancelBtn}}
                onClick={() => setShowAddForm(false)}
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
  header: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: "20px",
  },
  title: {
    fontSize: "24px",
    fontWeight: "bold",
    margin: 0,
  },
  addButton: {
    padding: "8px 16px",
    backgroundColor: "#3b82f6",
    color: "#ffffff",
    border: "none",
    borderRadius: "6px",
    cursor: "pointer",
    fontSize: "14px",
    fontWeight: "500",
  },
  primaryHint: {
    fontSize: "14px",
    color: "#6b7280",
    marginBottom: "20px",
  },
  primaryModel: {
    fontWeight: "600",
    color: "#3b82f6",
  },
  fallbackHint: {
    marginLeft: "16px",
  },
  fallbackModel: {
    fontWeight: "600",
  },
  modelList: {
    display: "flex",
    flexDirection: "column",
    gap: "12px",
  },
  emptyHint: {
    color: "#9ca3af",
    fontSize: "14px",
    textAlign: "center",
    padding: "40px",
  },
  modelCard: {
    border: "1px solid #e5e7eb",
    borderRadius: "8px",
    padding: "16px",
    backgroundColor: "#ffffff",
  },
  primaryCard: {
    borderColor: "#3b82f6",
    backgroundColor: "#eff6ff",
  },
  modelHeader: {
    display: "flex",
    alignItems: "center",
    gap: "8px",
    marginBottom: "8px",
  },
  modelId: {
    fontSize: "16px",
    fontWeight: "600",
  },
  providerTag: {
    fontSize: "12px",
    color: "#6b7280",
    backgroundColor: "#f3f4f6",
    padding: "2px 8px",
    borderRadius: "4px",
  },
  primaryTag: {
    fontSize: "12px",
    color: "#3b82f6",
    backgroundColor: "#dbeafe",
    padding: "2px 8px",
    borderRadius: "4px",
    fontWeight: "500",
  },
  modelInfo: {
    fontSize: "14px",
    color: "#4b5563",
    marginBottom: "8px",
  },
  infoSeparator: {
    color: "#d1d5db",
    margin: "0 4px",
  },
  editKeyBtn: {
    marginLeft: "8px",
    padding: "2px 8px",
    fontSize: "12px",
    color: "#3b82f6",
    backgroundColor: "transparent",
    border: "1px solid #3b82f6",
    borderRadius: "4px",
    cursor: "pointer",
  },
  editKeyRow: {
    display: "inline-flex",
    alignItems: "center",
    gap: "6px",
  },
  editKeyInput: {
    padding: "4px 8px",
    fontSize: "13px",
    border: "1px solid #d1d5db",
    borderRadius: "4px",
    width: "200px",
    boxSizing: "border-box" as const,
  },
  editKeyActionBtn: {
    padding: "3px 10px",
    fontSize: "12px",
    borderRadius: "4px",
    border: "none",
    cursor: "pointer",
    fontWeight: "500",
  },
  editKeySaveBtn: {
    backgroundColor: "#3b82f6",
    color: "#ffffff",
  },
  editKeyCancelBtn: {
    backgroundColor: "#f3f4f6",
    color: "#4b5563",
  },
  testResult: {
    fontSize: "13px",
    marginBottom: "8px",
  },
  testSuccess: {
    color: "#10b981",
  },
  testError: {
    color: "#ef4444",
  },
  testLoading: {
    fontSize: "13px",
    color: "#9ca3af",
    marginBottom: "8px",
  },
  actionButtons: {
    display: "flex",
    gap: "8px",
    paddingTop: "8px",
  },
  actionButton: {
    padding: "6px 12px",
    fontSize: "12px",
    border: "1px solid #d1d5db",
    borderRadius: "4px",
    cursor: "pointer",
    backgroundColor: "#ffffff",
  },
  setPrimaryBtn: {
    color: "#3b82f6",
  },
  testBtn: {
    color: "#4b5563",
  },
  deleteBtn: {
    color: "#ef4444",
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
  modalTitle: {
    fontSize: "18px",
    fontWeight: "600",
    marginBottom: "20px",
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
  input: {
    width: "100%",
    padding: "10px 12px",
    fontSize: "14px",
    border: "1px solid #d1d5db",
    borderRadius: "6px",
    boxSizing: "border-box",
  },
  select: {
    width: "100%",
    padding: "10px 12px",
    fontSize: "14px",
    border: "1px solid #d1d5db",
    borderRadius: "6px",
    backgroundColor: "#ffffff",
    boxSizing: "border-box",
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
  saveBtn: {
    backgroundColor: "#3b82f6",
    color: "#ffffff",
  },
  cancelBtn: {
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
