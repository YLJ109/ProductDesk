import { http } from "./http";
import type { LoginCodeResponse, LoginResponse } from '../types/auth'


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