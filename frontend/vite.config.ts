import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// defineConfig：为 Vite 配置提供类型提示。
export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': {
        // target（目标）：本地 FastAPI 服务地址。
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})