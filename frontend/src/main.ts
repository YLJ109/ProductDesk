import { createApp } from 'vue'
import './style.css'
import App from './App.vue'
import { router } from './router'

// 先安装路由，再挂载到 index.html 中的 #app。
createApp(App).use(router).mount('#app')