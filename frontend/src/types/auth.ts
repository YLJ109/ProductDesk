export interface LoginCodeResponse {
  message: string
  cooldown_seconds: number
}

export interface LoginResponse {
  needs_password: boolean

  setup_ticket: string | null
}

export interface CurrentUserResponse {
  is_platform_admin?: boolean
  avatar_url?: string | null
  id: string
  email: string
}

export interface CsrfTokenResponse {
  csrf_token: string
}

export interface PasswordResetRequest {
  email: string
  code: string
  password: string
}

export interface PasswordResetResponse {
  message: string
}
