import { createApp } from 'vue'
import './styles/base.css'
import './styles/tables.css'
import './styles/auth.css'
import App from './App.vue'
import { router } from './router'

createApp(App).use(router).mount('#app')
