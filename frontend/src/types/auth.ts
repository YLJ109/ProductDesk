// 申请验证码成功后，后端返回的数据结构。
// interface（接口）：用于 TypeScript 类型检查，不会发送给后端。
export interface LoginCodeResponse {
  message: string
  cooldown_seconds: number
}


// 验证码登录、首次设置密码共用的返回结构。
export interface LoginResponse {
  // true：需要先设置密码；false：已创建正式登录会话。
  needs_password: boolean

  // 设置密码的临时凭证；已有密码的账号返回 null。
  setup_ticket: string | null
}

export interface CurrentUserResponse {
  id: string
  email: string
}

export interface CsrfTokenResponse {
  csrf_token: string
}

// 提交密码重置时的请求数据。
export interface PasswordResetRequest {
  email: string
  code: string
  password: string
}

// 密码重置成功后的响应。
export interface PasswordResetResponse {
  message: string
}