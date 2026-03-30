// SkillsManager.tsx — Skills 管理视图
// Upgrade43B：展示已安装 Skill 列表，支持查看详情和安装新 Skill
// 当前为占位实现，后续可扩展完整功能

import { useEffect, useState } from "react";              // React hooks

// Skill 信息接口（与后端 /skills API 返回结构对齐）
interface SkillInfo {
  name: string;              // Skill 名称
  description: string;       // 描述
  version: string;           // 版本号
  tool_count: number;        // 工具数量
  allowed_tools: string[];   // 包含的工具列表
  path: string;              // 安装路径
  template_only: boolean;    // 是否为模板（无 tools.py）
  user_invocable: boolean;   // 是否支持斜杠命令
}

// Skills 管理主组件
export default function SkillsManager() {
  // Skill 列表状态
  const [skills, setSkills] = useState<{
    system_skills: SkillInfo[];
    user_templates: SkillInfo[];
  }>({ system_skills: [], user_templates: [] });
  // 加载中状态
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // 组件挂载时加载 Skill 列表
    fetch("/skills")                                         // 调用后端 /skills 接口
      .then((res) => res.json())                             // 解析 JSON
      .then((data) => setSkills({
        system_skills: data.system_skills || [],
        user_templates: data.user_templates || [],
      }))                                                    // 更新分类状态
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

      {/* 系统 Skill 列表 */}
      <h2 style={styles.sectionTitle}>系统 Skill</h2>
      {skills.system_skills.length === 0 ? (
        <p style={styles.empty}>暂无系统 Skill</p>
      ) : (
        <div style={styles.list}>
          {skills.system_skills.map((skill, i) => (
            <SkillCard key={`sys-${i}`} skill={skill} />
          ))}
        </div>
      )}

      {/* 用户模板列表 */}
      <h2 style={{...styles.sectionTitle, marginTop: "32px"}}>用户模板</h2>
      {skills.user_templates.length === 0 ? (
        <p style={styles.empty}>暂无用户模板</p>
      ) : (
        <div style={styles.list}>
          {skills.user_templates.map((skill, i) => (
            <TemplateCard key={`tpl-${i}`} skill={skill} />
          ))}
        </div>
      )}
    </div>
  );
}
// 系统 Skill 卡片组件
function SkillCard({ skill }: { skill: SkillInfo }) {
  return (
    <div style={styles.card}>
      <div style={styles.cardHeader}>
        <span style={styles.skillName}>{skill.name}</span>
        <span style={styles.skillVersion}>v{skill.version}</span>
        {skill.user_invocable && <span style={styles.invocableTag}>斜杠命令</span>}
      </div>
      <div style={styles.skillDesc}>{skill.description || "无描述"}</div>
      <div style={styles.tools}>
        <span style={styles.toolsLabel}>工具（{skill.tool_count}）：</span>
        {skill.allowed_tools && skill.allowed_tools.length > 0 ? (
          skill.allowed_tools.map((tool, j) => (
            <span key={j} style={styles.toolTag}>{tool}</span>
          ))
        ) : (
          <span style={styles.noTools}>无</span>
        )}
      </div>
    </div>
  );
}

// 用户模板卡片组件
function TemplateCard({ skill }: { skill: SkillInfo }) {
  return (
    <div style={{...styles.card, border: "1px dashed #d1d5db", backgroundColor: "#fafafa"}}>
      <div style={styles.cardHeader}>
        <span style={{...styles.skillName, color: "#6b7280"}}>{skill.name}</span>
        <span style={{...styles.skillVersion, backgroundColor: "#e5e7eb"}}>模板</span>
      </div>
      <div style={{...styles.skillDesc, color: "#4b5563"}}>{skill.description || "无描述"}</div>
      <div style={{...styles.tools, color: "#6b7280"}}>
        <span style={styles.toolsLabel}>说明文档（需补充 tools.py）</span>
      </div>
    </div>
  );
}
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
  invocableTag: {
    fontSize: "12px",
    color: "#059669",
    backgroundColor: "#d1fae5",
    padding: "2px 6px",
    borderRadius: "4px",
  },
  sectionTitle: {
    fontSize: "18px",
    fontWeight: "600",
    marginBottom: "16px",
    color: "#1f2937",
  },
};
