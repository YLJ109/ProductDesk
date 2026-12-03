import { http } from './http'
import type { HumanChallenge, HumanVerifyRequest, HumanVerifyResponse } from '../types/humanVerification'
import type {
  CurrentUserResponse,
  LoginCodeResponse,
  LoginResponse,
  PasswordResetRequest,
  PasswordResetResponse,
} from '../types/auth'

export async function requestLoginCode(email: string): Promise<LoginCodeResponse> {
  const response = await http.post<LoginCodeResponse>('/auth/code', { email }, { timeout: 30_000 })

  return response.data
}

export async function loginByCode(email: string, code: string): Promise<LoginResponse> {
  const response = await http.post<LoginResponse>('/auth/login/code', { email, code })

  return response.data
}

export async function setupPassword(ticket: string, password: string): Promise<LoginResponse> {
  const response = await http.post<LoginResponse>('/auth/password/setup', { ticket, password })

  return response.data
}

export async function getCurrentUser(recover = true): Promise<CurrentUserResponse> {
  const response = await http.get<CurrentUserResponse>('/auth/me', { skipAuthRecovery: !recover })
  return response.data
}

export async function logout(): Promise<void> {
  await http.delete('/auth/session')
}

export async function loginByPassword(
  email: string,
  password: string,
  verificationToken?: string,
): Promise<LoginResponse> {
  const response = await http.post<LoginResponse>('/auth/login/password', {
    email,
    password,
    verification_token: verificationToken,
  })

  return response.data
}

export async function requestPasswordResetCode(email: string): Promise<LoginCodeResponse> {
  const response = await http.post<LoginCodeResponse>('/auth/password/reset/code', { email }, { timeout: 30_000 })

  return response.data
}

export async function resetPassword(data: PasswordResetRequest): Promise<PasswordResetResponse> {
  const response = await http.post<PasswordResetResponse>('/auth/password/reset', data)

  return response.data
}

export async function requestHumanChallenge(email: string, signal?: AbortSignal): Promise<HumanChallenge> {
  const response = await http.post<HumanChallenge>('/auth/human/challenge', { email }, { signal })
  return response.data
}

export async function verifyHumanChallenge(
  data: HumanVerifyRequest,
  signal?: AbortSignal,
): Promise<HumanVerifyResponse> {
  const response = await http.post<HumanVerifyResponse>('/auth/human/verify', data, { signal })
  return response.data
}

export async function updateAvatar(file: File): Promise<CurrentUserResponse> {
  const data = new FormData()
  data.append('file', file)
  return (await http.put<CurrentUserResponse>('/auth/me/avatar', data)).data
}
export async function removeAvatar(): Promise<CurrentUserResponse> {
  return (await http.delete<CurrentUserResponse>('/auth/me/avatar')).data
}
