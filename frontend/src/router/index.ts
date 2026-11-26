import {createRouter, createWebHistory} from 'vue-router'
import ProductsView from '../views/ProductsView.vue'
import LoginView from '../views/LoginView.vue'

export const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),

    routes: [
        {
            path: '/login',
            name: 'login',
            component: LoginView,
        },
        {
            path: '/',
            redirect: '/products',
        },
        {  
            path: '/products',
            name: 'products',
            component: ProductsView,
        },
    ]
})
