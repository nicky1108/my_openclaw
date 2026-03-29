// gateway.ts — Gateway REST API 封装
// Upgrade43A：统一管理所有对 Gateway 后端的 HTTP 请求
// 开发环境通过 Vite proxy 转发，生产环境通过环境变量配置 base URL

// 基础 URL：开发环境走 Vite proxy（空字符串即可），生产环境可通过 VITE_GATEWAY_URL 覆盖
const BASE_URL = import.meta.env.VITE_GATEWAY_URL || "";  // 默认空串，走同域代理

/**
 * 获取系统概览数据（供 OverviewDashboard 仪表盘使用）
 * 返回：status, session_count, skill_count, uptime_seconds, memory_dir_exists
 */
export async function fetchOverview() {
  const res = await fetch(`${BASE_URL}/api/overview`);  // 发起 GET 请求到 /api/overview
  if (!res.ok) throw new Error(`fetchOverview failed: ${res.status}`);  // 非 2xx 抛出错误
  return res.json();  // 解析 JSON 响应体
}

/**
 * 获取所有 Session 列表（供 SessionsList 历史页面使用）
 * 返回：{ sessions: SessionSummary[], total: number }
 */
export async function fetchSessions() {
  const res = await fetch(`${BASE_URL}/api/sessions`);  // 发起 GET 请求到 /api/sessions
  if (!res.ok) throw new Error(`fetchSessions failed: ${res.status}`);  // 非 2xx 抛出错误
  return res.json();  // 解析 JSON 响应体
}

/**
 * 获取指定 Session 的消息历史（供 ChatView 视图使用）
 * @param sessionId 会话 ID
 * @param limit 返回消息数上限，默认 50 条
 */
export async function fetchSessionHistory(sessionId: string, limit = 50) {
  // 拼接 URL，带 limit 查询参数控制返回数量
  const res = await fetch(`${BASE_URL}/api/sessions/${sessionId}/history?limit=${limit}`);
  if (!res.ok) throw new Error(`fetchSessionHistory failed: ${res.status}`);  // 非 2xx 抛出错误
  return res.json();  // 解析 JSON 响应体
}

/**
 * Upgrade43C 新增：获取 Token 使用趋势数据（供 UsageChart 视图使用）
 * @param days 统计天数，默认 7 天
 * 返回：{ data: DayStat[], days: number }
 */
export async function fetchUsage(days: number = 7) {
  // 拼接 URL，带 days 查询参数控制统计范围
  const res = await fetch(`${BASE_URL}/api/usage?days=${days}`);
  if (!res.ok) throw new Error(`fetchUsage failed: ${res.status}`);  // 非 2xx 抛出错误
  return res.json();  // 解析 JSON 响应体
}

// ─── LLM 配置接口（Upgrade 43D）───

/**
 * 获取 LLM 配置（模型列表 + 主模型标识，Key 已脱敏）
 * 返回：{ llm: { primary_model, fallback_model, models: LLMModel[] } }
 */
export async function fetchLLMConfig() {
  const res = await fetch(`${BASE_URL}/api/config/llm`);
  if (!res.ok) throw new Error(`fetchLLMConfig failed: ${res.status}`);
  return res.json();
}

/**
 * 提交整个 llm 配置段（添加/删除模型用这个）
 * @param llm 完整的 LLM 配置对象
 */
export async function saveLLMConfig(llm: object) {
  const res = await fetch(`${BASE_URL}/api/config/llm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ llm }),
  });
  if (!res.ok) throw new Error(`saveLLMConfig failed: ${res.status}`);
  return res.json();
}

/**
 * 切换主模型（只更新 primary_model 字段）
 * @param model_id 模型 ID（如 "primary" 或 "fallback_0"）
 */
export async function setPrimaryModel(model_id: string) {
  const res = await fetch(`${BASE_URL}/api/config/llm/set_primary`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model_id }),
  });
  if (!res.ok) throw new Error(`setPrimaryModel failed: ${res.status}`);
  return res.json();
}

/**
 * 测试指定模型连通性
 * @param model_id 模型 ID
 * 返回：{ ok: boolean, duration_ms: number, error?: string }
 */
export async function testLLMModel(model_id: string) {
  const res = await fetch(`${BASE_URL}/api/config/llm/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model_id }),
  });
  if (!res.ok) throw new Error(`testLLMModel failed: ${res.status}`);
  return res.json();
}

// ─── Channel 配置接口（Upgrade 43D）───

/**
 * 获取所有渠道配置（Key 已脱敏）
 * 返回：{ channels: { [channel_name]: channel_config } }
 */
export async function fetchChannelsConfig() {
  const res = await fetch(`${BASE_URL}/api/config/channels`);
  if (!res.ok) throw new Error(`fetchChannelsConfig failed: ${res.status}`);
  return res.json();
}

/**
 * 保存指定渠道配置
 * @param channel 渠道名称（如 "dingtalk"）
 * @param params 渠道参数对象
 */
export async function saveChannelConfig(channel: string, params: object) {
  const res = await fetch(`${BASE_URL}/api/config/channels`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, params }),
  });
  if (!res.ok) throw new Error(`saveChannelConfig failed: ${res.status}`);
  return res.json();
}
