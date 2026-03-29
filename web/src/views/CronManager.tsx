// CronManager.tsx — 定时任务管理视图
// Upgrade43B：展示已注册的定时任务列表，支持查看状态和取消任务
// 当前为占位实现，后续可扩展完整功能

import { useEffect, useState } from "react";              // React hooks

// 定时任务信息接口
interface CronTask {
  task_id: string;           // 任务唯一标识
  description: string;       // 任务描述（执行时注入的指令）
  schedule: string;          // 调度规则（cron / interval / once）
  next_run: string;          // 下次执行时间
  enabled: boolean;          // 是否启用
}

// Cron 管理主组件
export default function CronManager() {
  // 任务列表状态
  const [tasks, setTasks] = useState<CronTask[]>([]);
  // 加载中状态
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // 组件挂载时加载任务列表
    loadTasks();
  }, []);                                                    // 空依赖数组 = 仅挂载时执行

  // 加载任务列表的异步函数
  async function loadTasks() {
    try {
      // 调用后端 /admin/crons 接口（如果存在）或使用模拟数据
      // 当前使用模拟数据展示，后续可对接真实接口
      const res = await fetch("/admin/crons");                // 尝试获取任务列表
      if (res.ok) {
        const data = await res.json();
        setTasks(data.tasks || []);
      } else {
        // 接口不存在时使用模拟数据
        setTasks([]);
      }
    } catch (e) {
      // 错误时使用空列表
      setTasks([]);
    } finally {
      setLoading(false);                                      // 结束加载状态
    }
  }

  if (loading) {
    return <div style={styles.loading}>加载中...</div>;
  }

  return (
    <div style={styles.container}>
      {/* 页面标题 */}
      <h1 style={styles.title}>定时任务管理</h1>

      {tasks.length === 0 ? (
        // 列表为空时显示占位提示
        <div style={styles.emptyState}>
          <div style={styles.emptyIcon}>&#128337;</div>
          <p style={styles.emptyText}>暂无定时任务</p>
          <p style={styles.emptyHint}>
            通过 schedule_task 工具可以创建定时任务
          </p>
        </div>
      ) : (
        // 任务列表
        <div style={styles.list}>
          {tasks.map((task) => (
            <div key={task.task_id} style={styles.card}>
              {/* 任务头部：ID + 启用状态 */}
              <div style={styles.cardHeader}>
                <span style={styles.taskId}>{task.task_id}</span>
                <span
                  style={{
                    ...styles.statusBadge,
                    backgroundColor: task.enabled ? "#dcfce7" : "#f3f4f6",  // 启用绿/禁用灰
                    color: task.enabled ? "#166534" : "#6b7280",
                  }}
                >
                  {task.enabled ? "启用" : "禁用"}
                </span>
              </div>
              {/* 任务描述 */}
              <div style={styles.taskDesc}>{task.description}</div>
              {/* 调度规则 + 下次执行时间 */}
              <div style={styles.taskMeta}>
                <span style={styles.metaItem}>
                  <span style={styles.metaLabel}>调度：</span>
                  {task.schedule}
                </span>
                <span style={styles.metaItem}>
                  <span style={styles.metaLabel}>下次执行：</span>
                  {task.next_run || "-"}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// 内联样式定义
const styles: Record<string, React.CSSProperties> = {
  container: {
    padding: "24px",                          // 页面内边距
  },
  title: {
    fontSize: "24px",                         // 标题字号
    fontWeight: "bold",                       // 粗体
    marginBottom: "20px",                     // 下边距
  },
  loading: {
    padding: "24px",                          // 内边距
    color: "#6b7280",                         // 灰色
  },
  emptyState: {
    textAlign: "center",                      // 居中
    padding: "40px 20px",                     // 内边距
  },
  emptyIcon: {
    fontSize: "48px",                         // 大号图标
    marginBottom: "12px",                     // 下边距
  },
  emptyText: {
    fontSize: "16px",                         // 字号
    color: "#6b7280",                         // 灰色
    margin: 0,                                // 去除默认 margin
    marginBottom: "8px",                      // 下边距
  },
  emptyHint: {
    fontSize: "14px",                         // 字号
    color: "#9ca3af",                         // 浅灰色
    margin: 0,                                // 去除默认 margin
  },
  list: {
    display: "flex",                          // 弹性布局
    flexDirection: "column",                  // 垂直排列
    gap: "12px",                              // 卡片间距
  },
  card: {
    border: "1px solid #e5e7eb",              // 灰色边框
    borderRadius: "8px",                      // 圆角
    padding: "16px",                          // 内边距
    backgroundColor: "#ffffff",               // 白色背景
  },
  cardHeader: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    justifyContent: "space-between",          // 两端对齐
    marginBottom: "8px",                      // 下边距
  },
  taskId: {
    fontSize: "15px",                         // 字号
    fontWeight: "600",                        // 半粗体
    fontFamily: "monospace",                  // 等宽字体
  },
  statusBadge: {
    fontSize: "12px",                         // 小号字
    padding: "2px 8px",                       // 内边距
    borderRadius: "4px",                      // 圆角
  },
  taskDesc: {
    fontSize: "14px",                         // 字号
    color: "#4b5563",                         // 深灰色
    marginBottom: "8px",                      // 下边距
  },
  taskMeta: {
    display: "flex",                          // 水平排列
    gap: "16px",                              // 间距
    fontSize: "13px",                         // 字号
    color: "#6b7280",                         // 灰色
  },
  metaItem: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
  },
  metaLabel: {
    color: "#9ca3af",                         // 浅灰色标签
  },
};
