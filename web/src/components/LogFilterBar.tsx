// frontend/src/components/LogFilterBar.tsx
// 过滤栏：模块 / 级别 / 时间范围 / Session ID 输入 / 关键词搜索 / 实时开关

import { type LogFilter } from '../pages/LogsPage'

interface Props {
  filter: LogFilter
  liveMode: boolean
  onFilterChange: (f: LogFilter) => void
  onToggleLive: () => void
}

export default function LogFilterBar({ filter, liveMode, onFilterChange, onToggleLive }: Props) {
  // 修改某一个过滤字段
  const set = (key: keyof LogFilter, value: string) =>
    onFilterChange({ ...filter, [key]: value })

  const selectStyle = { padding: '4px 8px', borderRadius: 4, border: '1px solid #d9d9d9' }
  const inputStyle = { ...selectStyle, width: 120 }

  return (
    <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap', alignItems: 'center' }}>
      {/* 模块过滤下拉 */}
      <select style={selectStyle} value={filter.module} onChange={e => set('module', e.target.value)}>
        <option value="">全部模块</option>
        <option value="llm">llm</option>
        <option value="tool">tool</option>
        <option value="session">session</option>
        <option value="channel">channel</option>
      </select>
      {/* 级别过滤下拉 */}
      <select style={selectStyle} value={filter.level} onChange={e => set('level', e.target.value)}>
        <option value="">全部级别</option>
        <option value="DEBUG">DEBUG</option>
        <option value="INFO">INFO</option>
        <option value="WARNING">WARNING</option>
        <option value="ERROR">ERROR</option>
      </select>
      {/* 时间范围下拉 */}
      <select style={selectStyle} value={filter.timeRange} onChange={e => set('timeRange', e.target.value as any)}>
        <option value="today">今天</option>
        <option value="1h">最近 1 小时</option>
        <option value="24h">最近 24 小时</option>
      </select>
      {/* Session ID 输入框 */}
      <input
        style={inputStyle}
        placeholder="Session ID"
        value={filter.session_id}
        onChange={e => set('session_id', e.target.value)}
      />
      {/* 关键词搜索 */}
      <input
        style={{ ...inputStyle, width: 160 }}
        placeholder="🔍 关键词搜索"
        value={filter.keyword}
        onChange={e => set('keyword', e.target.value)}
      />
      {/* 实时/历史模式切换按钮 */}
      <button
        onClick={onToggleLive}
        style={{
          padding: '4px 12px', borderRadius: 4, cursor: 'pointer',
          background: liveMode ? '#52c41a' : '#f0f0f0',
          color: liveMode ? '#fff' : '#333',
          border: 'none', fontWeight: 500
        }}
      >
        {liveMode ? '● 实时' : '○ 历史'}
      </button>
    </div>
  )
}
