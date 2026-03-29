import { defineConfig } from 'vite'          // Vite 配置函数
import react from '@vitejs/plugin-react'      // React 插件（支持 JSX 转换和 Fast Refresh）

// Upgrade43A：Vite 配置，含 API 代理和 WebSocket 代理
export default defineConfig({
  plugins: [react()],                         // 注册 React 插件

  server: {
    port: 5173,                               // 开发服务器端口（默认 5173）
    proxy: {
      // 将 /api 前缀的请求代理到后端 Gateway 服务
      '/api': {
        target: 'http://localhost:8765',       // 后端 Gateway 地址
        changeOrigin: true,                    // 修改请求头的 Origin（避免 CORS 问题）
      },
      // 将 /ws 前缀的 WebSocket 连接代理到后端
      '/ws': {
        target: 'ws://localhost:8765',         // 后端 WebSocket 地址
        ws: true,                              // 启用 WebSocket 代理
      },
      // 代理 /sessions 和 /skills 等已有接口（向后兼容）
      '/sessions': {
        target: 'http://localhost:8765',       // 后端地址
        changeOrigin: true,                    // 修改 Origin
      },
      '/skills': {
        target: 'http://localhost:8765',       // 后端地址
        changeOrigin: true,                    // 修改 Origin
      },
    },
  },
})
