import { createRouter, createWebHistory } from 'vue-router'
import { isAxiosError } from 'axios'

import ProductsView from '../views/ProductsView.vue'
import LoginView from '../views/LoginView.vue'
import PasswordResetView from '../views/PasswordResetView.vue'

import { getCurrentUser } from '../api/auth'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),

  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { title: '登录' },
    },
    {
      path: '/',
      redirect: '/products',
    },

    {
      path: '/forgot-password',
      name: 'password-reset',
      component: PasswordResetView,
      meta: { title: '重置密码' },
    },
    {
      path: '/products',
      name: 'products',
      component: ProductsView,

      meta: { requiresAuth: true, title: '产品管理' },
    },
  ],
})

router.beforeEach(async (to) => {
  if (!to.meta.requiresAuth) return true

  try {
    await getCurrentUser()
    return true
  } catch (error: unknown) {
    if (isAxiosError(error) && error.response?.status === 401) {
      return { name: 'login' }
    }
  }
  return {
    name: 'login',
    query: { reason: 'auth-unavailable' },
  }
})

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = `${String(to.meta.title ?? '首页')} · 产品工作台`
})
