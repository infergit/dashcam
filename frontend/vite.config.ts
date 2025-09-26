import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import DevTools from 'vite-plugin-vue-devtools'
import { resolve } from 'path'

export default defineConfig(({ mode }) => ({
  plugins: [
    vue(),
    // 在开发环境注入内嵌 DevTools，页面右下角会出现 Vue 图标
    DevTools()
  ],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src')
    }
  },
  // 如果希望在生产构建后仍然启用（慎用，可能增大包体）可以开启：
  // define: { __VUE_PROD_DEVTOOLS__: true },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      }
    }
  }
}))