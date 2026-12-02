import { invitationReturnPath } from '../utils/loginRedirect'
import { routes } from './routes'
import { createRouter, createWebHistory } from 'vue-router'
import { isAxiosError } from 'axios'

import { getCurrentUser } from '../api/auth'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),

  routes,
})

router.beforeEach(async (to) => {
  if (!to.meta.requiresAuth) return true

  try {
    await getCurrentUser()
    return true
  } catch (error: unknown) {
    if (isAxiosError(error) && error.response?.status === 401) {
      return { name: 'login', query: { redirect: invitationReturnPath(to.path) } }
    }
  }
  return {
    name: 'login',
    query: { reason: 'auth-unavailable', redirect: invitationReturnPath(to.path) },
  }
})

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = `${String(to.meta.title ?? '首页')} · 产品服务工作台`
})
