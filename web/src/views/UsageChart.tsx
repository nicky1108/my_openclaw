// UsageChart.tsx — Token 使用趋势图视图
// Upgrade43C：展示最近 7/14/30 天的每日 Token 用量和请求数折线图
// 使用 recharts 库实现响应式图表

import { useEffect, useState } from "react";              // React hooks
import {
  LineChart,                                             // 折线图组件
  Line,                                                  // 折线组件
  XAxis,                                                 // X 轴组件
  YAxis,                                                 // Y 轴组件
  CartesianGrid,                                         // 网格线组件
  Tooltip,                                               // 悬浮提示组件
  ResponsiveContainer,                                   // 响应式容器
} from "recharts";
import { fetchUsage } from "../api/gateway";              // Gateway API：获取 Usage 数据

// 每日统计数据接口（与后端 /api/usage 返回格式对应）
interface DayStat {
  date: string;              // 日期字符串（YYYY-MM-DD）
  total_tokens: number;      // 当天 token 总用量
  requests: number;          // 当天请求数
}

// Usage 统计视图主组件
export default function UsageChart() {
  // 图表数据状态
  const [data, setData] = useState<DayStat[]>([]);
  // 显示天数状态（默认 7 天）
  const [days, setDays] = useState(7);
  // 加载中状态
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // days 变化时重新加载数据
    setLoading(true);                                        // 开始加载
    fetchUsage(days)                                         // 调用 API
      .then((res) => setData(res.data || []))                // 更新数据（空值兜底）
      .catch(console.error)                                  // 错误打印到控制台
      .finally(() => setLoading(false));                     // 结束加载状态
  }, [days]);                                                // days 变化时触发

  return (
    <div style={styles.container}>
      {/* 标题栏 + 时间范围切换按钮 */}
      <div style={styles.header}>
        <h1 style={styles.title}>Token 使用统计</h1>
        {/* 时间范围切换按钮组 */}
        <div style={styles.buttonGroup}>
          {[7, 14, 30].map((d) => (
            <button
              key={d}                                        // React 列表渲染 key
              style={{
                ...styles.rangeBtn,                          // 基础按钮样式
                // 当前选中项高亮显示
                ...(days === d ? styles.rangeBtnActive : {}),
              }}
              onClick={() => setDays(d)}                     // 点击切换天数
            >
              {d} 天
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        // 加载中：显示占位提示
        <div style={styles.loading}>加载中...</div>
      ) : (
        <>
          {/* Token 用量折线图 */}
          <div style={styles.chartCard}>
            <div style={styles.chartLabel}>每日 Token 用量</div>
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={data}>
                {/* 背景网格线 */}
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                {/* X 轴：日期 */}
                <XAxis
                  dataKey="date"                             // 数据键：日期
                  tick={{ fontSize: 12, fill: "#6b7280" }}   // 刻度字体样式
                />
                {/* Y 轴：数值 */}
                <YAxis tick={{ fontSize: 12, fill: "#6b7280" }} />
                {/* 悬浮提示 */}
                <Tooltip
                  contentStyle={{ fontSize: 12, borderRadius: 4 }}
                />
                {/* 折线：Token 数 */}
                <Line
                  type="monotone"                            // 平滑曲线
                  dataKey="total_tokens"                     // 数据键
                  stroke="#3b82f6"                           // 线条颜色（蓝色）
                  name="Token 数"                            // 图例名称
                  dot={false}                                // 不显示数据点
                  strokeWidth={2}                            // 线条宽度
                />
              </LineChart>
            </ResponsiveContainer>
          </div>

          {/* 请求数折线图 */}
          <div style={{ ...styles.chartCard, marginTop: "16px" }}>
            <div style={styles.chartLabel}>每日 LLM 请求数</div>
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={data}>
                {/* 背景网格线 */}
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                {/* X 轴：日期 */}
                <XAxis
                  dataKey="date"                             // 数据键：日期
                  tick={{ fontSize: 12, fill: "#6b7280" }}   // 刻度字体样式
                />
                {/* Y 轴：数值 */}
                <YAxis tick={{ fontSize: 12, fill: "#6b7280" }} />
                {/* 悬浮提示 */}
                <Tooltip
                  contentStyle={{ fontSize: 12, borderRadius: 4 }}
                />
                {/* 折线：请求数 */}
                <Line
                  type="monotone"                            // 平滑曲线
                  dataKey="requests"                         // 数据键
                  stroke="#10b981"                           // 线条颜色（绿色）
                  name="请求数"                              // 图例名称
                  dot={false}                                // 不显示数据点
                  strokeWidth={2}                            // 线条宽度
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </>
      )}
    </div>
  );
}

// 内联样式定义
const styles: Record<string, React.CSSProperties> = {
  container: {
    padding: "24px",                          // 页面内边距
  },
  header: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    justifyContent: "space-between",          // 两端对齐
    marginBottom: "24px",                     // 下边距
  },
  title: {
    fontSize: "24px",                         // 标题字号
    fontWeight: "bold",                       // 粗体
    margin: 0,                                // 去除默认 margin
  },
  buttonGroup: {
    display: "flex",                          // 水平排列
    gap: "8px",                               // 按钮间距
  },
  rangeBtn: {
    padding: "6px 16px",                      // 按钮内边距
    fontSize: "14px",                         // 字号
    border: "1px solid #d1d5db",              // 灰色边框
    borderRadius: "6px",                      // 圆角
    backgroundColor: "#ffffff",               // 白色背景
    cursor: "pointer",                        // 手型指针
    transition: "all 0.15s",                  // 过渡动画
  },
  rangeBtnActive: {
    backgroundColor: "#3b82f6",               // 蓝色背景（选中状态）
    color: "#ffffff",                         // 白色文字
    borderColor: "#3b82f6",                   // 蓝色边框
  },
  loading: {
    color: "#6b7280",                         // 灰色文字
    padding: "16px 0",                        // 上下边距
  },
  chartCard: {
    border: "1px solid #e5e7eb",              // 灰色边框
    borderRadius: "8px",                      // 圆角
    padding: "16px",                          // 内边距
    backgroundColor: "#ffffff",               // 白色背景
  },
  chartLabel: {
    fontSize: "14px",                         // 标签字号
    color: "#6b7280",                         // 灰色文字
    marginBottom: "12px",                     // 下边距
  },
};
