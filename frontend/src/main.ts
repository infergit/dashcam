import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'

const app = createApp(App)

app.use(createPinia())
app.use(router)
app.use(ElementPlus)

// 显式开启 devtools 支持（主要在某些嵌入式/无扩展浏览器环境下）
if (import.meta.env?.DEV) {
	// Vue 3 默认 dev 环境已启用，此处加一行更直观
	// @ts-expect-error: devtools 属性在类型里是可选的运行时字段
	app.config.devtools = true
}

app.mount('#app')