import { responseError } from '../utils/requestError'
import { fetchEventSource } from '@microsoft/fetch-event-source'
import { http, notifyUnauthorized } from './http'
import type { AgentRun, TicketDraft } from '../types/agent'
import type { CsrfTokenResponse } from '../types/auth'
import type { Conversation, ConversationTurn, ExecutionTrace, StoredMessage } from '../types/conversation'
import type { KnowledgeBaseAnswerSource } from '../types/knowledgeBase'

function path(workspaceId: string, baseId: string): string {
  return `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(baseId)}/conversations`
}

export async function createConversation(
  workspaceId: string,
  baseId: string,
  signal: AbortSignal,
  mode: Conversation['mode'],
  title: string,
  productId?: string,
): Promise<Conversation> {
  return (
    await http.post<Conversation>(
      path(workspaceId, baseId),
      { mode, title: title.trim().slice(0, 50), product_id: productId || undefined },
      { signal },
    )
  ).data
}

export async function listConversations(workspaceId: string, baseId: string, mode: Conversation['mode'], page = 1) {
  return (
    await http.get<{ items: Conversation[]; total: number }>(path(workspaceId, baseId), {
      params: { mode, page, page_size: 20 },
    })
  ).data
}

export async function readMessages(workspaceId: string, baseId: string, id: string, signal: AbortSignal) {
  const messages: StoredMessage[] = []
  let position = 0
  while (true) {
    const { data } = await http.get<{ items: StoredMessage[]; has_more: boolean }>(
      `${path(workspaceId, baseId)}/${encodeURIComponent(id)}/messages`,
      { params: { after_position: position, limit: 100 }, signal },
    )
    messages.push(...data.items)
    if (!data.has_more) return messages
    const next = data.items.at(-1)?.position ?? 0
    if (next <= position) throw new Error('历史消息分页异常，请刷新重试')
    position = next
  }
}

export async function streamConversation(
  workspaceId: string,
  baseId: string,
  id: string,
  content: string,
  requestId: string,
  options: {
    signal: AbortSignal
    onText: (text: string) => void
    onSources: (sources: KnowledgeBaseAnswerSource[]) => void
    onDraft: (draft: TicketDraft) => void
    onExisting: (turn: ConversationTurn) => void
    onProgress?: (text: string) => void
    onExecution?: (trace: ExecutionTrace) => void
    onApproval?: (run: AgentRun) => void
    onApprovalError?: (message: string) => void
  },
): Promise<void> {
  const csrf = await http.get<CsrfTokenResponse>('/auth/csrf', { signal: options.signal })
  options.signal.throwIfAborted()
  let finished = false
  await fetchEventSource(
    `${http.defaults.baseURL}${path(workspaceId, baseId)}/${encodeURIComponent(id)}/messages/stream`,
    {
      method: 'POST',
      credentials: 'same-origin',
      signal: options.signal,
      openWhenHidden: true,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        'X-CSRF-Token': csrf.data.csrf_token,
      },
      body: JSON.stringify({
        request_id: requestId,
        content,
      }),
      async onopen(response) {
        if (response.status === 401) notifyUnauthorized()
        if (!response.ok) {
          const body = await response.json().catch(() => null)
          throw new Error(responseError(body?.detail, `请求失败：${response.status}`))
        }
        if (!response.headers.get('content-type')?.includes('text/event-stream')) throw new Error('服务未返回流式响应')
      },
      onmessage(event) {
        if (!event.data) return
        const value = JSON.parse(event.data)
        if (event.event === 'progress') options.onProgress?.(value.text)
        if (event.event === 'execution') options.onExecution?.(value)
        if (event.event === 'sources') options.onSources(value)
        if (event.event === 'draft') options.onDraft(value)
        if (event.event === 'approval') options.onApproval?.(value)
        if (event.event === 'approval_error') options.onApprovalError?.(value.message)
        if (event.event === 'delta') options.onText(value.text)
        if (event.event === 'existing') {
          options.onExisting(value)
          finished = true
        }
        if (event.event === 'done') finished = true
        if (event.event === 'error') throw new Error(value.message)
      },
      onclose() {
        if (!finished) throw new Error('连接中断，请刷新对话确认保存状态')
      },
      onerror(error) {
        throw error
      }, // 不自动重试生成请求。
    },
  )
  options.signal.throwIfAborted()
}

// 两类对话共用管理接口，删除由服务端重新检查所有权。
export async function renameConversation(workspaceId: string, baseId: string, id: string, title: string) {
  return (await http.patch<Conversation>(`${path(workspaceId, baseId)}/${encodeURIComponent(id)}`, { title })).data
}
export async function deleteConversation(workspaceId: string, baseId: string, id: string) {
  await http.delete(`${path(workspaceId, baseId)}/${encodeURIComponent(id)}`)
}
