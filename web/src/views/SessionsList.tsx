// SessionsList.tsx — Sessions 历史列表视图
// Upgrade43A：展示所有历史 Session，点击条目可进入 Chat 视图
// 按最后更新时间倒序排列，显示话题标题和消息数量

import { useEffect, useState } from "react";          // React hooks：副作用和状态管理
import { fetchSessions } from "../api/gateway";        // Gateway API：获取 Session 列表

// Session 摘要接口定义（与后端 /api/sessions 返回格式对应）
interface SessionSummary {
  session_id: string;          // 会话唯一标识
  topic: string | null;        // 话题标题（可能为 null，未设置时显示 session_id 前缀）
  message_count: number;       // 消息条数
  updated_at: string;          // 最后更新时间字符串
}

// 组件 Props 接口
interface Props {
  onSelectSession: (sessionId: string) => void;  // 点击 Session 时的回调（由父组件处理导航）
  onNewSession?: () => void;                     // 新建对话按钮回调
}

// 会话历史列表主组件
export default function SessionsList({ onSelectSession, onNewSession }: Props) {
  // Session 列表状态
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  // 加载中状态
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // 组件挂载时异步加载 Session 列表
    fetchSessions()
      .then((data) => setSessions(data.sessions || []))  // 取 sessions 数组，空值兜底
      .catch(console.error)                                // 错误打印到控制台
      .finally(() => setLoading(false));                   // 无论成功失败都结束加载状态
  }, []);  // 空依赖数组 = 仅在挂载时执行一次

  // 加载中：显示占位提示
  if (loading) return <div style={styles.loading}>加载中...</div>;

  return (
    <div style={styles.container}>
      {/* 页面标题 + 新建按钮 */}
      <div style={styles.header}>
        <h1 style={styles.title}>会话历史</h1>
        {onNewSession && (
          <button style={styles.newBtn} onClick={onNewSession}>
            + 新建对话
          </button>
        )}
      </div>

      {sessions.length === 0 ? (
        // 列表为空时显示占位提示
        <p style={styles.empty}>暂无历史会话</p>
      ) : (
        // 会话列表
        <div style={styles.list}>
          {sessions.map((s) => (
            <div
              key={s.session_id}                          // React 列表渲染需要唯一 key
              style={styles.item}
              onClick={() => onSelectSession(s.session_id)}  // 点击触发父组件回调
              onMouseEnter={(e) => {
                // 鼠标悬停时变色（模拟 hover 效果）
                (e.currentTarget as HTMLDivElement).style.backgroundColor = "#f9fafb";
              }}
              onMouseLeave={(e) => {
                // 鼠标离开时恢复原色
                (e.currentTarget as HTMLDivElement).style.backgroundColor = "#ffffff";
              }}
            >
              {/* 左侧：话题标题 + 更新时间 */}
              <div style={styles.itemInfo}>
                {/* 话题标题（未设置时截取 session_id 前 8 位加省略号） */}
                <div style={styles.itemTitle}>
                  {s.topic || s.session_id.slice(0, 8) + "..."}
                </div>
                {/* 最后更新时间（灰色小字） */}
                <div style={styles.itemTime}>{s.updated_at}</div>
              </div>

              {/* 右侧：消息数量角标 */}
              <div style={styles.itemCount}>
                {s.message_count} 条消息
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// 内联样式定义（保持组件独立，不依赖外部 CSS 框架）
const styles: Record<string, React.CSSProperties> = {
  container: {
    padding: "24px",                          // 页面内边距
  },
  header: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    justifyContent: "space-between",          // 两端对齐
    marginBottom: "16px",                     // 下边距
  },
  title: {
    fontSize: "24px",                         // 标题字号
    fontWeight: "bold",                       // 粗体
    margin: 0,                                // 去除默认 margin
  },
  newBtn: {
    padding: "8px 16px",                      // 内边距
    fontSize: "14px",                         // 字号
    fontWeight: "500",                        // 中等粗体
    color: "#ffffff",                         // 白色文字
    backgroundColor: "#3b82f6",               // 蓝色背景
    border: "none",                           // 无边框
    borderRadius: "8px",                      // 圆角
    cursor: "pointer",                        // 手型指针
  },
  loading: {
    padding: "16px",                          // 内边距
    color: "#6b7280",                         // 灰色
  },
  empty: {
    color: "#6b7280",                         // 灰色提示文字
  },
  list: {
    display: "flex",                          // 弹性布局
    flexDirection: "column" as const,         // 垂直排列
    gap: "8px",                               // 条目间距
  },
  item: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    justifyContent: "space-between",          // 两端对齐
    padding: "12px",                          // 内边距
    border: "1px solid #e5e7eb",              // 灰色边框
    borderRadius: "8px",                      // 圆角
    cursor: "pointer",                        // 鼠标指针变手型（提示可点击）
    backgroundColor: "#ffffff",               // 白色背景
    transition: "background-color 0.15s",     // 背景色过渡动画
  },
  itemInfo: {
    flex: 1,                                  // 占据剩余空间
  },
  itemTitle: {
    fontWeight: "500",                        // 中等粗体
    fontSize: "15px",                         // 标题字号
  },
  itemTime: {
    fontSize: "13px",                         // 小号字
    color: "#9ca3af",                         // 浅灰色
    marginTop: "2px",                         // 上间距
  },
  itemCount: {
    fontSize: "13px",                         // 小号字
    color: "#6b7280",                         // 灰色
    marginLeft: "16px",                       // 与左侧内容保持间距
    whiteSpace: "nowrap" as const,            // 不换行
  },
};
