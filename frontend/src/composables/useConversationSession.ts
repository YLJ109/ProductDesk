import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { createConversation, readMessages, streamConversation } from '../api/conversations'
import type { ChatMessage, ChatViewState, StoredMessage } from '../types/conversation'
import { requestError } from '../utils/requestError'
import { createRequestId } from '../utils/requestId'
import { useChatApproval } from './useChatApproval'

export interface ConversationSessionProps {
  productId?: string
  workspaceId: string
  knowledgeBaseId: string
  agent: boolean
  conversationId?: string
  viewState?: ChatViewState
}
interface SessionEvents {
  (event: 'started'): void
  (event: 'saved'): void
  (event: 'unavailable'): void
  (event: 'created', id: string): void
}
// 历史、流式发送与取消共享同一生命周期；DOM滚动通过回调交给组件。
export function useConversationSession(
  props: ConversationSessionProps,
  emit: SessionEvents,
  follow: (force?: boolean) => void,
  restoreScroll: (state: ChatViewState) => void,
  focus: () => void,
) {
  const messages = ref<ChatMessage[]>([])
  const question = ref(props.viewState?.draft ?? '')
  let controller: AbortController | null = null
  let generation = 0
  const activeId = ref(props.conversationId ?? '')
  const historyLoading = ref(false)
  const historyError = ref('')
  const settling = ref(false)
  const busy = ref(false)
  const { draftAction, draftErrors, actOnDraft, actionable, draftStatus } = useChatApproval(
    props,
    activeId,
    messages,
    busy,
    () => blocked.value,
    () => emit('saved'),
    follow,
  )

  const blocked = computed(
    () =>
      !!draftAction.value ||
      historyLoading.value ||
      !!historyError.value ||
      settling.value ||
      messages.value.some((item) => item.state === 'pending'),
  )
  let disposed = false
  let historyController: AbortController | null = null
  let poll: ReturnType<typeof setTimeout> | undefined

  function restored(item: StoredMessage): ChatMessage {
    return {
      executionTrace: item.execution_trace,
      createdAt: item.created_at,
      requestId: item.request_id,
      role: item.role,
      text: item.content,
      draft: item.draft,
      sources: item.references ?? [],
      unavailableSources: item.unavailable_sources ?? 0,
      state:
        item.status === 'generating'
          ? 'pending'
          : item.status === 'completed'
            ? 'done'
            : item.status === 'stopped'
              ? 'stopped'
              : 'error',
    }
  }

  async function loadHistory(initial = false): Promise<void> {
    if (!activeId.value || disposed || busy.value) return
    clearTimeout(poll)
    historyController?.abort()
    const request = new AbortController()
    historyController = request
    if (initial) historyLoading.value = true
    historyError.value = ''
    try {
      const rows = await readMessages(props.workspaceId, props.knowledgeBaseId, activeId.value, request.signal)
      if (disposed || request.signal.aborted) return
      // 空白失败记录只保留在服务端，刷新后不再占据聊天区域。
      messages.value = rows
        .filter(
          (item) =>
            !(
              item.role === 'assistant' &&
              ['failed', 'stopped'].includes(item.status) &&
              !item.content.trim() &&
              !item.draft
            ),
        )
        .map(restored)
      settling.value = false
      if (initial && props.viewState) restoreScroll(props.viewState)
      else follow(initial)
      if (rows.some((item) => item.status === 'generating')) poll = setTimeout(() => void loadHistory(), 2000)
    } catch (cause) {
      if (!disposed && !request.signal.aborted) {
        // 失效链接回到新对话；网络和服务器错误仍保留重试入口。
        if (isAxiosError(cause) && cause.response?.status === 404) emit('unavailable')
        else historyError.value = requestError(cause, '历史消息加载失败')
      }
    } finally {
      if (!disposed && historyController === request) historyLoading.value = false
    }
  }

  function stop(): void {
    generation++
    controller?.abort()
    controller = null
    const last = messages.value.at(-1)
    if (last?.state === 'pending') last.state = 'stopped'
    busy.value = false
    follow()
    focus()
    if (activeId.value && !disposed) {
      settling.value = true
      poll = setTimeout(() => void loadHistory(), 1000)
    }
  }

  async function submit(): Promise<void> {
    const text = question.value.trim()
    if (!text || busy.value || blocked.value) return
    emit('started')
    const sequence = ++generation
    const request = new AbortController()
    controller = request
    const requestId = createRequestId()
    messages.value.push(
      { role: 'user', text, requestId, createdAt: new Date().toISOString() },
      { role: 'assistant', text: '', requestId, createdAt: new Date().toISOString(), state: 'pending', sources: [] },
    )
    const reply = messages.value[messages.value.length - 1]!
    question.value = ''
    busy.value = true
    follow(true)
    try {
      if (!activeId.value) {
        const conversation = await createConversation(
          props.workspaceId,
          props.knowledgeBaseId,
          request.signal,
          props.agent ? 'agent' : 'knowledge',
          text,
          props.productId,
        )
        if (sequence !== generation) return
        activeId.value = conversation.id
        emit('created', conversation.id)
      }
      await streamConversation(props.workspaceId, props.knowledgeBaseId, activeId.value, text, requestId, {
        signal: request.signal,
        onProgress(text) {
          if (sequence === generation) reply.progress = text
        },
        onExecution(value) {
          if (sequence === generation) reply.executionTrace = value
        },
        onSources(value) {
          if (sequence === generation) reply.sources = value
        },
        onText(chunk) {
          if (sequence !== generation) return
          reply.text += chunk
          follow()
        },
        onDraft(draft) {
          if (sequence === generation) {
            reply.draft = draft
            follow()
          }
        },
        onApproval(run) {
          if (sequence === generation) reply.run = run
        },
        onApprovalError(message) {
          if (sequence === generation && reply.draft?.id) draftErrors.value[reply.draft.id] = message
        },
        onExisting(turn) {
          if (sequence === generation) Object.assign(reply, restored(turn.assistant_message))
        },
      })
      if (sequence === generation) {
        if (reply.state === 'pending') reply.state = 'done'
        follow()
        emit('saved')
      }
    } catch (cause) {
      if (sequence !== generation) return
      reply.text = ''
      reply.sources = []
      reply.draft = null
      reply.state = 'error'
      reply.error = cause instanceof Error ? cause.message : requestError(cause, '请求失败，请重试')
    } finally {
      if (sequence === generation) {
        busy.value = false
        controller = null
      }
    }
  }

  function retry(): void {
    const previous = messages.value.at(-2)
    if (previous?.role === 'user') question.value = previous.text
  }

  onMounted(() => {
    if (activeId.value) void loadHistory(true)
  })
  onBeforeUnmount(() => {
    disposed = true
    clearTimeout(poll)
    historyController?.abort()
    stop()
  })
  return {
    messages,
    question,
    activeId,
    busy,
    blocked,
    historyLoading,
    historyError,
    settling,
    draftAction,
    draftErrors,
    actOnDraft,
    actionable,
    draftStatus,
    loadHistory,
    submit,
    stop,
    retry,
  }
}
