import axios from 'axios'
import type { CsrfTokenResponse } from '../types/auth'

export const http = axios.create({
  baseURL: '/api/v1',

  timeout: 10_000, // 请求超时，毫秒
})

http.interceptors.request.use(async (config) => {
  const method = (config.method ?? 'get').toUpperCase()

  if (['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    return config
  }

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

  const csrfPath = isPreloginRequest ? '/auth/prelogin/csrf' : '/auth/csrf'

  const response = await http.get<CsrfTokenResponse>(csrfPath)

  // Token 获取失败时中止原请求，不绕过校验。
  config.headers.set('X-CSRF-Token', response.data.csrf_token)

  return config
})
