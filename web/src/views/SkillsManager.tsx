// SkillsManager.tsx — Skills 管理视图
// Upgrade43B：展示已安装 Skill 列表，支持查看详情和安装新 Skill
// 当前为占位实现，后续可扩展完整功能

import { useEffect, useState } from "react";              // React hooks

// Skill 信息接口
interface SkillInfo {
  name: string;              // Skill 名称
  description: string;       // 描述
  version: string;           // 版本号
  tools: string[];           // 包含的工具列表
  path: string;              // 安装路径
}

// Skills 管理主组件
export default function SkillsManager() {
  // Skill 列表状态
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  // 加载中状态
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // 组件挂载时加载 Skill 列表
    fetch("/skills")                                         // 调用后端 /skills 接口
      .then((res) => res.json())                             // 解析 JSON
      .then((data) => setSkills(data.skills || []))          // 更新状态（空值兜底）
      .catch(console.error)                                  // 错误打印到控制台
      .finally(() => setLoading(false));                     // 结束加载状态
  }, []);                                                    // 空依赖数组 = 仅挂载时执行

  if (loading) {
    return <div style={styles.loading}>加载中...</div>;
  }

  return (
    <div style={styles.container}>
      {/* 页面标题 */}
      <h1 style={styles.title}>Skills 管理</h1>

      {skills.length === 0 ? (
        // 列表为空时显示占位提示
        <p style={styles.empty}>暂无已安装的 Skill</p>
      ) : (
        // Skill 列表
        <div style={styles.list}>
          {skills.map((skill, i) => (
            <div key={i} style={styles.card}>
              {/* Skill 名称 + 版本 */}
              <div style={styles.cardHeader}>
                <span style={styles.skillName}>{skill.name}</span>
                <span style={styles.skillVersion}>v{skill.version}</span>
              </div>
              {/* Skill 描述 */}
              <div style={styles.skillDesc}>{skill.description || "无描述"}</div>
              {/* 工具列表 */}
              <div style={styles.tools}>
                <span style={styles.toolsLabel}>工具：</span>
                {skill.tools && skill.tools.length > 0 ? (
                  skill.tools.map((tool, j) => (
                    <span key={j} style={styles.toolTag}>{tool}</span>
                  ))
                ) : (
                  <span style={styles.noTools}>无</span>
                )}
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
  empty: {
    color: "#6b7280",                         // 灰色文字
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
    gap: "8px",                               // 间距
    marginBottom: "8px",                      // 下边距
  },
  skillName: {
    fontSize: "16px",                         // 字号
    fontWeight: "600",                        // 半粗体
  },
  skillVersion: {
    fontSize: "12px",                         // 小号字
    color: "#6b7280",                         // 灰色
    backgroundColor: "#f3f4f6",               // 浅灰背景
    padding: "2px 6px",                       // 内边距
    borderRadius: "4px",                      // 圆角
  },
  skillDesc: {
    fontSize: "14px",                         // 字号
    color: "#4b5563",                         // 深灰色
    marginBottom: "8px",                      // 下边距
  },
  tools: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    flexWrap: "wrap",                         // 允许换行
    gap: "6px",                               // 间距
  },
  toolsLabel: {
    fontSize: "13px",                         // 字号
    color: "#6b7280",                         // 灰色
  },
  toolTag: {
    fontSize: "12px",                         // 小号字
    backgroundColor: "#dbeafe",               // 浅蓝背景
    color: "#1d4ed8",                         // 蓝色文字
    padding: "2px 8px",                       // 内边距
    borderRadius: "4px",                      // 圆角
  },
  noTools: {
    fontSize: "13px",                         // 字号
    color: "#9ca3af",                         // 浅灰色
  },
};
