import { http } from "./http";
import type { HumanChallenge, HumanVerifyRequest, HumanVerifyResponse } from '../types/humanVerification'
import type {
  CurrentUserResponse,
  LoginCodeResponse,
  LoginResponse,
  PasswordResetRequest,
  PasswordResetResponse,
} from '../types/auth'

export async function requestLoginCode(email:string):Promise<LoginCodeResponse> {

    const response = await http.post<LoginCodeResponse>(
    '/auth/code',
    { email },
    { timeout: 30_000 },
  )

  // response 是 Axios 的完整响应，包含状态码、响应头等。
  // response.data 才是后端返回的 JSON 数据。
  return response.data
    
}

// 提交邮箱和验证码。
// 返回 needs_password，决定直接进入页面还是先设置密码。
export async function loginByCode(email: string, code: string): Promise<LoginResponse> {
  const response = await http.post<LoginResponse>(
    '/auth/login/code',
    { email, code },
  )

  return response.data
}


// 使用临时凭证完成首次设置密码。
// 密码原文通过请求提交，数据库保存哈希。
export async function setupPassword(ticket: string, password: string): Promise<LoginResponse> {
  const response = await http.post<LoginResponse>(
    '/auth/password/setup',
    { ticket, password },
  )

  return response.data
}

export async function getCurrentUser(): Promise<CurrentUserResponse> {
  const response = await http.get<CurrentUserResponse>('/auth/me')
  return response.data
}

export async function logout(): Promise<void> {
  // http 拦截器会自动获取正式会话的 CSRF Token，并添加请求头。
  await http.delete('/auth/session')
}

// 使用邮箱和密码登录。
// email：邮箱；password：用户输入的原始密码，不去除空格。
// Promise<LoginResponse>：成功后得到与验证码登录相同的响应结构。
export async function loginByPassword(email: string, password: string, verificationToken?: string): Promise<LoginResponse> {
  const response = await http.post<LoginResponse>(
    '/auth/login/password',
    { email, password, verification_token: verificationToken },
  )

  return response.data
}

// 申请重置密码验证码。
// 发送邮件可能较慢，与登录验证码一样使用 30 秒超时。
export async function requestPasswordResetCode(email: string): Promise<LoginCodeResponse> {
  const response = await http.post<LoginCodeResponse>(
    '/auth/password/reset/code',
    { email },
    { timeout: 30_000 },
  )

  return response.data
}

// 提交邮箱、重置验证码和新密码。
// 不在这里修改密码内容，也不自动登录。
export async function resetPassword(data: PasswordResetRequest): Promise<PasswordResetResponse> {
  const response = await http.post<PasswordResetResponse>(
    '/auth/password/reset',
    data,
  )

  return response.data
}

export async function requestHumanChallenge(email: string, signal?: AbortSignal): Promise<HumanChallenge> {
  const response = await http.post<HumanChallenge>('/auth/human/challenge', { email }, { signal })
  return response.data
}

export async function verifyHumanChallenge(data: HumanVerifyRequest, signal?: AbortSignal): Promise<HumanVerifyResponse> {
  const response = await http.post<HumanVerifyResponse>('/auth/human/verify', data, { signal })
  return response.data
}
