import axios from 'axios'
import type { CsrfTokenResponse } from '../types/auth'

export const http = axios.create({
  baseURL: '/api/v1',

  // 毫秒：10_000 表示 10 秒。
  timeout: 10_000,
})


// 【新增】请求发送前，统一补充 CSRF 防伪令牌。
http.interceptors.request.use(async (config) => {
  const method = (config.method ?? 'get').toUpperCase()

  // 只读请求直接放行，也避免获取 Token 时递归获取自己。
  if (['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    return config
  }

  // 明确列出预登录操作；退出登录仍使用正式会话 Token。
  const preloginPaths = [
    '/auth/human/challenge',
    '/auth/human/verify',
    '/auth/code',
    '/auth/login/code',
    '/auth/login/password',
    '/auth/password/setup',
    '/auth/password/reset/code',
    '/auth/password/reset',
  ]

  const isPreloginRequest = preloginPaths.includes(config.url ?? '')

  // 登录前：读取预登录 Token。
  // 其他修改操作：读取正式登录会话的 Token。
  const csrfPath = isPreloginRequest
    ? '/auth/prelogin/csrf'
    : '/auth/csrf'

  // 两种接口的响应结构相同，复用 types/auth.ts 中的类型。
  const response = await http.get<CsrfTokenResponse>(csrfPath)

  // 获取失败会停止原请求，不跳过校验继续提交。
  config.headers.set('X-CSRF-Token', response.data.csrf_token)

  return config
})
