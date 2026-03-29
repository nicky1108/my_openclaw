// OverviewDashboard.tsx — Overview 仪表盘视图
// Upgrade43A：展示系统健康状态和关键指标，首页默认展示
// 每 10 秒自动刷新数据，保持仪表盘信息实时性

import { useEffect, useState } from "react";          // React hooks：副作用和状态管理
import { fetchOverview } from "../api/gateway";        // Gateway API：获取系统概览数据

// 概览数据接口定义（与后端 /api/overview 返回格式对应）
interface OverviewData {
  status: string;              // 系统状态："online" 或 "offline"
  session_count: number;       // 当前活跃会话数量
  skill_count: number;         // 已安装 Skill 数量
  uptime_seconds: number;      // 服务运行时长（秒）
  memory_dir_exists: boolean;  // 记忆目录是否存在
}

// 仪表盘主组件：展示系统概览信息
export default function OverviewDashboard() {
  // 概览数据状态：null 表示尚未加载
  const [data, setData] = useState<OverviewData | null>(null);
  // 加载中状态：控制 loading 提示显示
  const [loading, setLoading] = useState(true);
  // 错误状态：加载失败时存储错误信息
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // 组件挂载时立即加载一次概览数据
    loadOverview();
    // 每 10 秒刷新一次数据（保持仪表盘信息实时性）
    const timer = setInterval(loadOverview, 10000);
    // 组件卸载时清理定时器，防止内存泄漏
    return () => clearInterval(timer);
  }, []);  // 空依赖数组 = 仅在挂载/卸载时执行

  // 异步加载概览数据
  async function loadOverview() {
    try {
      const result = await fetchOverview();  // 调用 API 获取数据
      setData(result);                       // 更新数据状态
      setError(null);                        // 清除之前的错误
    } catch (e: unknown) {
      // 加载失败时设置错误信息，不崩溃整个页面
      const msg = e instanceof Error ? e.message : "未知错误";
      setError(msg);
    } finally {
      setLoading(false);                     // 无论成功失败都结束加载状态
    }
  }

  // 把秒数格式化为可读的运行时长（如 "2h 15m" 或 "5m"）
  function formatUptime(seconds: number): string {
    const h = Math.floor(seconds / 3600);              // 计算小时数
    const m = Math.floor((seconds % 3600) / 60);       // 计算剩余分钟数
    return h > 0 ? `${h}h ${m}m` : `${m}m`;            // 有小时则显示小时+分钟，否则只显示分钟
  }

  // 加载中：显示占位提示
  if (loading) return <div style={styles.loading}>加载中...</div>;
  // 加载出错：显示红色错误提示
  if (error) return <div style={styles.error}>加载失败：{error}</div>;
  // 数据为空：不渲染（理论上不会出现）
  if (!data) return null;

  return (
    <div style={styles.container}>
      {/* 页面标题 */}
      <h1 style={styles.title}>系统概览</h1>

      {/* 状态指示器：绿色圆点 + 文字 */}
      <div style={styles.statusRow}>
        <div
          style={{
            ...styles.statusDot,
            // 在线显示绿色，离线显示红色
            backgroundColor: data.status === "online" ? "#22c55e" : "#ef4444",
          }}
        />
        <span>Gateway {data.status === "online" ? "在线" : "离线"}</span>
      </div>

      {/* 关键指标卡片网格：2x2 布局 */}
      <div style={styles.grid}>
        {/* 活跃会话数 */}
        <MetricCard label="活跃会话" value={data.session_count} unit="个" />
        {/* 已安装 Skill 数 */}
        <MetricCard label="已安装 Skill" value={data.skill_count} unit="个" />
        {/* 服务运行时长 */}
        <MetricCard label="运行时长" value={formatUptime(data.uptime_seconds)} />
        {/* 记忆目录状态 */}
        <MetricCard
          label="记忆目录"
          value={data.memory_dir_exists ? "存在" : "缺失"}
        />
      </div>
    </div>
  );
}

// 指标卡片子组件：展示单个关键指标
function MetricCard({
  label,
  value,
  unit = "",
}: {
  label: string;   // 指标名称（如 "活跃会话"）
  value: unknown;  // 指标值（数字或字符串）
  unit?: string;   // 单位（可选，如 "个"）
}) {
  return (
    <div style={styles.card}>
      {/* 指标名称标签 */}
      <div style={styles.cardLabel}>{label}</div>
      {/* 指标值 + 单位 */}
      <div style={styles.cardValue}>
        {String(value)}
        {/* 有单位时在值后面显示小号灰色单位文字 */}
        {unit && <span style={styles.cardUnit}>{unit}</span>}
      </div>
    </div>
  );
}

// 内联样式定义（避免依赖外部 CSS 框架，保持组件独立）
const styles: Record<string, React.CSSProperties> = {
  container: {
    padding: "24px",                          // 页面内边距
  },
  title: {
    fontSize: "24px",                         // 标题字号
    fontWeight: "bold",                       // 粗体
    marginBottom: "16px",                     // 标题下边距
  },
  statusRow: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    gap: "8px",                               // 元素间距
    marginBottom: "24px",                     // 行下边距
  },
  statusDot: {
    width: "12px",                            // 圆点宽
    height: "12px",                           // 圆点高
    borderRadius: "50%",                      // 圆形
  },
  grid: {
    display: "grid",                          // 网格布局
    gridTemplateColumns: "repeat(2, 1fr)",    // 2 列等宽
    gap: "16px",                              // 卡片间距
  },
  card: {
    backgroundColor: "#ffffff",               // 白色背景
    border: "1px solid #e5e7eb",              // 灰色边框
    borderRadius: "8px",                      // 圆角
    padding: "16px",                          // 内边距
    boxShadow: "0 1px 3px rgba(0,0,0,0.05)", // 轻微阴影
  },
  cardLabel: {
    fontSize: "14px",                         // 标签字号
    color: "#6b7280",                         // 灰色文字
    marginBottom: "4px",                      // 标签下边距
  },
  cardValue: {
    fontSize: "28px",                         // 值字号（大号突出）
    fontWeight: "600",                        // 半粗体
  },
  cardUnit: {
    fontSize: "14px",                         // 单位字号（小号）
    marginLeft: "4px",                        // 左间距
    color: "#9ca3af",                         // 浅灰色
  },
  loading: {
    padding: "16px",                          // 内边距
    color: "#6b7280",                         // 灰色
  },
  error: {
    padding: "16px",                          // 内边距
    color: "#ef4444",                         // 红色（错误提示）
  },
};
