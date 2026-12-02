import { createApp } from 'vue'
import './styles/base.css'
import './styles/tables.css'
import './styles/auth.css'
import './styles/forms.css'
import App from './App.vue'
import { router } from './router'
import { loadClientConfig } from './api/clientConfig'

createApp(App).use(router).mount('#app')

void loadClientConfig()
