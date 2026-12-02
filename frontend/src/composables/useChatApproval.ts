import { onBeforeUnmount, ref, type Ref } from 'vue'
import { prepareApproval, resumeApproval } from '../api/agent'
import type { TicketDraft } from '../types/agent'
import type { HistoricalDraft, ChatMessage } from '../types/conversation'
import { requestError } from '../utils/requestError'

// 审批独立持有请求与错误状态；离开页面后的响应不能修改消息。
export function useChatApproval(
  props: { workspaceId: string; knowledgeBaseId: string },
  activeId: Ref<string>,
  messages: Ref<ChatMessage[]>,
  busy: Ref<boolean>,
  isBlocked: () => boolean,
  saved: () => void,
  follow: () => void,
) {
  const draftAction = ref('')
  const draftErrors = ref<Record<string, string>>({})
  const approvalController = new AbortController()
  let disposed = false
  function actionable(draft: TicketDraft | HistoricalDraft): boolean {
    return !!draft.id && !!draft.version && (draft.status === 'draft' || draft.status === 'pending')
  }

  // 刷新后先按原消息找回执行，再恢复审批；不直接调用旧建单接口。
  async function actOnDraft(message: ChatMessage, action: 'confirm' | 'cancel'): Promise<void> {
    const draft = message.draft
    if (!draft || !actionable(draft) || isBlocked() || busy.value) return
    const id = draft.id!
    if (draftStatus(draft) === '已过期') return
    draftAction.value = id
    draftErrors.value[id] = ''
    try {
      if (!message.requestId || !activeId.value) throw new Error('缺少消息编号，请刷新对话后重试')
      const run =
        message.run ??
        (await prepareApproval(
          props.workspaceId,
          props.knowledgeBaseId,
          activeId.value,
          message.requestId,
          approvalController.signal,
        ))
      if (disposed) return
      message.run = run
      const result = await resumeApproval(
        props.workspaceId,
        props.knowledgeBaseId,
        activeId.value,
        run,
        action,
        approvalController.signal,
      )
      if (disposed) return
      for (const item of messages.value) {
        if (item.draft?.id === id) {
          item.run = result.run
          item.draft = {
            ...item.draft,
            status: result.run.status === 'completed' ? 'confirmed' : 'cancelled',
            ticket_id: result.ticket?.id ?? null,
          }
        }
      }
      saved()
      follow()
    } catch (cause) {
      if (!disposed) draftErrors.value[id] = requestError(cause, '操作结果未确认，请刷新状态后重试')
    } finally {
      if (!disposed) draftAction.value = ''
    }
  }

  function draftStatus(draft: TicketDraft | HistoricalDraft): string {
    if (draft.status === 'confirmed') return '已确认'
    if (draft.status === 'cancelled') return '已取消'
    if (draft.expires_at && new Date(draft.expires_at).getTime() <= Date.now()) return '已过期'
    return '待确认'
  }

  onBeforeUnmount(() => {
    disposed = true
    approvalController.abort()
  })
  return { draftAction, draftErrors, actOnDraft, actionable, draftStatus }
}
