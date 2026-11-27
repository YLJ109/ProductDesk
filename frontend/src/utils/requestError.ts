import { isAxiosError } from 'axios'

export function requestError(error: unknown, fallback: string, validationMessage?: string): string {
  if (!isAxiosError<{ detail?: unknown }>(error)) return fallback
  const detail = error.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string')
    return detail.message
  if (error.response?.status === 422 && validationMessage) return validationMessage
  return fallback
}

export function retryAfterSeconds(error: unknown): number {
  if (!isAxiosError(error)) return 0
  const seconds = Number(error.response?.headers['retry-after'])
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : 0
}
