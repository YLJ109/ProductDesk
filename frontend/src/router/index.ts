import { createRouter, createWebHistory } from 'vue-router'
import { isAxiosError } from 'axios'

import ProductsView from '../views/ProductsView.vue'
import LoginView from '../views/LoginView.vue'
import PasswordResetView from '../views/PasswordResetView.vue'

// 【新增】路由守卫通过接口确认身份。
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
    // 【新增】找回密码属于公开页面，不要求已经登录。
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

      // 路由元信息：标记这个页面需要登录。
      // 这个标记本身不会检查身份，下面的守卫负责读取它。
      meta: { requiresAuth: true, title: '产品管理' },
    },
  ],
})

router.beforeEach(async (to) =>{
    if(!to.meta.requiresAuth) return true

    try{
        await getCurrentUser()
        return true
    }catch(error:unknown){
        if(isAxiosError(error) && error.response?.status === 401){
            return {name:'login'}
        }
    }
    return {
        name:'login',
        query:{reason:'auth-unavailable'}
    }
})

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = `${String(to.meta.title ?? '首页')} · 产品工作台`
})
