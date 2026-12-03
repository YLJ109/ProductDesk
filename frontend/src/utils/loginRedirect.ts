// 返回地址仅接受已知站内业务路径；仅保留明确使用的查询参数。
export function invitationReturnPath(value: unknown): string | undefined {
  if (
    typeof value !== 'string' ||
    /[\\\s%]/.test(value.split('?')[0] || '') ||
    !value.startsWith('/') ||
    value.startsWith('//')
  )
    return
  const url = new URL(value, 'https://productdesk.invalid')
  const path = url.pathname
  if (
    !/^(?:\/(?:products|knowledge|me|support(?:\/knowledge)?|chat\/(?:agent|knowledge))|\/platform\/(?:models|audits|workspaces|tasks|users)|\/w\/[A-Za-z0-9_-]+\/(?:tickets|usage|products(?:\/[A-Za-z0-9_-]+)?|knowledge(?:\/[A-Za-z0-9_-]+\/documents)?|manage(?:\/[A-Za-z0-9_-]+)?)|\/invitations\/[A-Za-z0-9_-]{43})$/.test(
      path,
    )
  )
    return
  const query = new URLSearchParams()
  for (const key of ['ticketId', 'workspaceId', 'knowledgeBaseId', 'productId', 'conversationId']) {
    const entry = url.searchParams.get(key)
    if (entry && /^[A-Za-z0-9_-]{1,100}$/.test(entry)) query.set(key, entry)
  }
  return path + (query.size ? `?${query}` : '')
}
