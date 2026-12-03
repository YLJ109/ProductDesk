import { invitationReturnPath } from '../utils/loginRedirect'
import { routes } from './routes'
import { createRouter, createWebHistory } from 'vue-router'
import { isAxiosError } from 'axios'

import { setUnauthorizedRecovery, finishUnauthorizedRecovery } from '../api/http'
import { getCurrentUser } from '../api/auth'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),

  routes,
})

let recovering = false
setUnauthorizedRecovery(() => {
  const route = router.currentRoute.value
  if (recovering) return
  if (!route.meta.requiresAuth) {
    finishUnauthorizedRecovery()
    return
  }
  recovering = true
  void router.replace({ name: 'login', query: { redirect: invitationReturnPath(route.fullPath) } }).finally(() => {
    recovering = false
    finishUnauthorizedRecovery()
  })
})

router.beforeEach(async (to) => {
  if (!to.meta.requiresAuth) return true

  try {
    await getCurrentUser(false)
    return true
  } catch (error: unknown) {
    if (isAxiosError(error) && error.response?.status === 401) {
      return { name: 'login', query: { redirect: invitationReturnPath(to.fullPath) } }
    }
  }
  return {
    name: 'auth-unavailable',
    query: { redirect: invitationReturnPath(to.fullPath) },
  }
})

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = `${String(to.meta.title ?? '首页')} · 产品服务工作台`
})
