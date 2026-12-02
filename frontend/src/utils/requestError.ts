import { isAxiosError } from 'axios'

// Axios 与流式请求共用解析，避免把校验数组直接转成字符串。
export function responseError(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') {
    return ['Not Found', 'Internal Server Error', 'Bad Gateway', 'Service Unavailable'].includes(detail)
      ? fallback
      : detail
  }
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {
      content: '问题内容',
      question: '问题内容',
      query: '检索问题',
      request_id: '请求编号',
    }
    const messages = detail
      .map((item: unknown) => {
        if (!item || typeof item !== 'object') return ''
        const issue = item as { loc?: unknown; type?: unknown; ctx?: { max_length?: unknown; min_length?: unknown } }
        const field = Array.isArray(issue.loc)
          ? issue.loc.find((part) => typeof part === 'string' && part in fields)
          : undefined
        if (field && ['content', 'question', 'query'].includes(field)) {
          if (typeof issue.ctx?.max_length === 'number')
            return `${fields[field]}不能超过 ${issue.ctx.max_length} 个字符`
          if (typeof issue.ctx?.min_length === 'number')
            return `${fields[field]}至少需要 ${issue.ctx.min_length} 个字符`
        }
        return field ? `${fields[field]}格式不正确，请检查后重试` : ''
      })
      .filter(Boolean)
    return [...new Set(messages)].join('；') || fallback
  }
  if (detail && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string')
    return detail.message
  return fallback
}

export function requestError(error: unknown, fallback: string, validationMessage?: string): string {
  if (!isAxiosError<{ detail?: unknown }>(error)) return fallback
  const detail = error.response?.data?.detail
  return responseError(detail, error.response?.status === 422 && validationMessage ? validationMessage : fallback)
}

export function retryAfterSeconds(error: unknown): number {
  if (!isAxiosError(error)) return 0
  const seconds = Number(error.response?.headers['retry-after'])
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : 0
}
