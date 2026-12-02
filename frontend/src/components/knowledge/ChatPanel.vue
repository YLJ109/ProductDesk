<script setup lang="ts">
import { chatInputMaxChars } from '../../api/clientConfig'
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { chatMarkdown as markdown } from '../../utils/chatMarkdown'
import { createConversation, readMessages, streamConversation } from '../../api/conversations'
import { prepareApproval, resumeApproval } from '../../api/agent'
import type { ExecutionTrace, HistoricalDraft, StoredMessage } from '../../types/conversation'
import { requestError } from '../../utils/requestError'
import type { AgentRun, TicketDraft } from '../../types/agent'
import type { KnowledgeBaseAnswerSource } from '../../types/knowledgeBase'
import AppIcon from '../common/AppIcon.vue'
import SourceContextDialog from './SourceContextDialog.vue'
import ExecutionSummary from './ExecutionSummary.vue'
const selectedSource = ref<KnowledgeBaseAnswerSource>()

interface ChatViewState {
  draft: string
  scrollTop: number
  atBottom: boolean
}
const props = defineProps<{
  productName?: string
  productId?: string
  workspaceId: string
  knowledgeBaseId: string
  agent: boolean
  conversationId?: string
  viewState?: ChatViewState
}>()
const emit = defineEmits<{
  started: []
  created: [id: string]
  saved: []
  unavailable: []
  viewState: [value: { key: string; state: ChatViewState }]
}>()
interface Message {
  executionTrace?: ExecutionTrace
  createdAt?: string
  requestId?: string
  run?: AgentRun
  role: 'user' | 'assistant'
  text: string
  state?: 'pending' | 'done' | 'stopped' | 'error'
  error?: string
  sources?: KnowledgeBaseAnswerSource[]
  unavailableSources?: number
  draft?: TicketDraft | HistoricalDraft | null
}
const messages = ref<Message[]>([])
const copied = ref('')
function useSuggestion(text: string): void {
  question.value = text
  void nextTick(() => input.value?.focus())
}
async function copyAnswer(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
    copied.value = '已复制'
  } catch {
    copied.value = '复制失败，请选择正文复制'
  }
}
// 两种模式共用服务端历史与流式发送。
const question = ref(props.viewState?.draft ?? '')
// 首条和相隔五分钟的消息显示时间，避免逐条重复。
function timeLabel(index: number): string {
  const current = messages.value[index]?.createdAt
  const previous = messages.value[index - 1]?.createdAt
  if (!current) return ''
  if (
    previous &&
    new Date(current).getTime() - new Date(previous).getTime() < 300000 &&
    new Date(current).toDateString() === new Date(previous).toDateString()
  )
    return ''
  return new Date(current).toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
const activeId = ref(props.conversationId ?? '')
const historyLoading = ref(false)
const historyError = ref('')
const settling = ref(false)
const draftAction = ref('')
const draftErrors = ref<Record<string, string>>({})
const blocked = computed(
  () =>
    !!draftAction.value ||
    historyLoading.value ||
    !!historyError.value ||
    settling.value ||
    messages.value.some((item) => item.state === 'pending'),
)
const approvalController = new AbortController()
let disposed = false
let historyController: AbortController | null = null
let poll: ReturnType<typeof setTimeout> | undefined

function restored(item: StoredMessage): Message {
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
    if (initial && props.viewState) {
      void nextTick(() => {
        if (output.value)
          output.value.scrollTop = props.viewState!.atBottom ? output.value.scrollHeight : props.viewState!.scrollTop
      })
    } else follow(initial)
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

const busy = ref(false)
const output = ref<HTMLElement | null>(null)
const input = ref<HTMLTextAreaElement | null>(null)
let atBottom = props.viewState?.atBottom ?? true
let scrollTop = props.viewState?.scrollTop ?? 0
let visible = true
const composing = ref(false) // 中文输入法选字时的回车不能发送。
function openCitation(event: MouseEvent, sources?: KnowledgeBaseAnswerSource[]): void {
  const number = (event.target as Element).closest<HTMLElement>('[data-source-number]')?.dataset.sourceNumber
  if (number) selectedSource.value = sources?.find((source) => source.number === Number(number))
}
markdown.disable('image') // 不加载模型输出中的外部图片。
let controller: AbortController | null = null
let generation = 0

function follow(force = false): void {
  if (force) atBottom = true
  if (!atBottom || !visible) return
  void nextTick(() => {
    if (visible && atBottom && output.value) output.value.scrollTop = output.value.scrollHeight
  })
}

function trackScroll(): void {
  const area = output.value
  if (area && visible) {
    scrollTop = area.scrollTop
    atBottom = area.scrollHeight - area.scrollTop - area.clientHeight < 80
  }
}

function keydown(event: KeyboardEvent): void {
  if (event.key !== 'Enter' || event.shiftKey || composing.value || event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  if (!busy.value) void submit() // 正在回答时保留输入，不排队发送。
}

function stop(): void {
  generation++
  controller?.abort()
  controller = null
  const last = messages.value.at(-1)
  if (last?.state === 'pending') last.state = 'stopped'
  busy.value = false
  follow()
  input.value?.focus()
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
  const requestId = crypto.randomUUID()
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

function date(value: string): string {
  return new Date(value).toLocaleString('zh-CN')
}
function actionable(draft: TicketDraft | HistoricalDraft): boolean {
  return !!draft.id && !!draft.version && (draft.status === 'draft' || draft.status === 'pending')
}

// 刷新后先按原消息找回执行，再恢复审批；不直接调用旧建单接口。
async function actOnDraft(message: Message, action: 'confirm' | 'cancel'): Promise<void> {
  const draft = message.draft
  if (!draft || !actionable(draft) || blocked.value || busy.value) return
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
    emit('saved')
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
onMounted(() => {
  if (activeId.value) void loadHistory(true)
})
onDeactivated(() => {
  visible = false
})
onActivated(() => {
  visible = true
  void nextTick(() => {
    if (output.value) output.value.scrollTop = atBottom ? output.value.scrollHeight : scrollTop
  })
})
onBeforeUnmount(() => {
  emit('viewState', {
    key: `${props.workspaceId}:${props.knowledgeBaseId}:${activeId.value || 'new'}`,
    state: { draft: question.value, scrollTop, atBottom },
  })
  disposed = true
  approvalController.abort()
  clearTimeout(poll)
  historyController?.abort()
  stop()
})
</script>

<template>
  <SourceContextDialog
    v-if="selectedSource"
    :workspace-id="workspaceId"
    :knowledge-base-id="knowledgeBaseId"
    :parent-id="selectedSource.id"
    :version-id="selectedSource.version_id"
    @close="selectedSource = undefined"
  />
  <div class="chat-panel">
    <div class="chat-thread">
      <slot name="header" />
      <p v-if="historyLoading" class="message-status" role="status">正在读取消息…</p>
      <p v-if="historyError" class="message-error" role="alert">
        {{ historyError }} <button @click="loadHistory(true)">重试</button>
      </p>
      <p v-if="copied" class="message-status" role="status">{{ copied }}</p>
      <p v-if="settling" class="message-status" role="status">正在确认保存状态…</p>
      <div ref="output" class="message-list" tabindex="0" aria-label="对话消息" @scroll="trackScroll">
        <div v-if="!messages.length" class="empty">
          <AppIcon :name="agent ? 'sparkles' : 'chat'" />
          <p>{{ agent ? '今天需要处理什么问题？' : '需要查找什么资料？' }}</p>
          <div class="suggestions">
            <button @click="useSuggestion('请根据产品资料说明操作步骤：')">查操作步骤<AppIcon name="arrow" /></button>
            <button @click="useSuggestion('请根据产品资料帮我排查故障，现象是：')">
              排查故障<AppIcon name="arrow" />
            </button>
            <button v-if="agent" @click="useSuggestion('请帮我整理售后草稿，产品和问题是：')">
              整理售后草稿<AppIcon name="arrow" />
            </button>
          </div>
        </div>
        <template v-for="(message, index) in messages" :key="index"
          ><time v-if="timeLabel(index)" class="time-divider">{{ timeLabel(index) }}</time>
          <div class="message-row" :class="message.role">
            <div v-if="message.role === 'assistant'" class="avatar"><img src="/productdesk-mark.svg" alt="" /></div>
            <div class="message-content" :class="{ notice: message.error && !message.text && !message.draft }">
              <div v-if="message.role === 'assistant' && message.text" class="assistant-name">智能助手</div>
              <div class="answer-card" :class="{ 'has-answer': message.text }">
                <article
                  v-if="message.text"
                  class="message-bubble markdown"
                  :class="{ streaming: message.state === 'pending' }"
                  @click="openCitation($event, message.sources)"
                  v-html="markdown.render(message.text, { sources: message.sources })"
                />
                <div
                  v-if="message.state === 'pending' && !message.text"
                  class="thinking"
                  role="status"
                  aria-label="正在回答"
                >
                  <i /><i /><i />
                </div>
                <p v-if="message.state === 'stopped'" class="message-status">已停止</p>
                <div v-if="message.error" class="message-error" role="alert">
                  {{ message.error }} <button v-if="index === messages.length - 1" @click="retry">重新编辑</button>
                </div>
                <section v-if="message.draft" class="draft" aria-label="售后草稿">
                  <header>
                    <strong>售后草稿</strong><span>{{ draftStatus(message.draft) }}</span>
                  </header>
                  <dl>
                    <dt>产品</dt>
                    <dd>
                      {{ message.draft.product_name
                      }}<span v-if="message.draft.product_sku !== message.draft.product_name">
                        · {{ message.draft.product_sku }}</span
                      >
                    </dd>
                    <dt>问题</dt>
                    <dd>{{ message.draft.subject }}</dd>
                    <dt>详情</dt>
                    <dd>{{ message.draft.description }}</dd>
                    <template v-if="message.draft.expires_at"
                      ><dt>有效期</dt>
                      <dd>{{ date(message.draft.expires_at) }}</dd></template
                    >
                  </dl>
                  <small>{{ message.draft.id ? '已保存' : '未保存' }}</small>
                  <p v-if="message.draft.status === 'confirmed'" class="ticket-result" role="status">
                    售后单已创建<span v-if="'ticket_id' in message.draft && message.draft.ticket_id">
                      · {{ message.draft.ticket_id }}</span
                    >
                  </p>
                  <div v-if="actionable(message.draft) && message.state !== 'pending'" class="draft-actions">
                    <button
                      type="button"
                      :disabled="busy || blocked || draftStatus(message.draft) === '已过期'"
                      @click="actOnDraft(message, 'cancel')"
                    >
                      取消草稿
                    </button>
                    <button
                      type="button"
                      class="confirm-ticket primary"
                      :disabled="busy || blocked || draftStatus(message.draft) === '已过期'"
                      @click="actOnDraft(message, 'confirm')"
                    >
                      {{ draftAction === message.draft.id ? '提交中…' : '确认建单' }}
                    </button>
                  </div>
                  <div v-if="message.draft.id && draftErrors[message.draft.id]" class="message-error" role="alert">
                    {{ draftErrors[message.draft.id] }}
                    <button type="button" :disabled="busy || !!draftAction" @click="loadHistory(true)">刷新状态</button>
                  </div>
                </section>
                <div
                  v-if="
                    message.sources?.length ||
                    (message.role === 'assistant' && message.executionTrace?.steps.length) ||
                    (message.role === 'assistant' && message.text && message.state !== 'pending')
                  "
                  class="answer-footer"
                >
                  <div class="answer-metadata">
                    <details v-if="message.sources?.length" class="sources">
                      <summary>参考资料 · {{ message.sources.length }}</summary>
                      <details v-for="source in message.sources" :key="source.id">
                        <summary>[{{ source.number }}] {{ source.title || '正文片段' }}</summary>
                        <p>{{ source.content }}</p>
                        <button class="compact-button" @click="selectedSource = source">定位原文</button>
                      </details>
                    </details>
                    <ExecutionSummary
                      v-if="message.role === 'assistant'"
                      :trace="message.executionTrace"
                      :pending="message.state === 'pending'"
                    />
                  </div>
                  <div
                    v-if="message.role === 'assistant' && message.text && message.state !== 'pending'"
                    class="answer-actions"
                  >
                    <button class="copy-answer compact-button quiet-button" @click="copyAnswer(message.text)">
                      <AppIcon name="copy" />复制
                    </button>
                  </div>
                </div>
                <p v-if="message.unavailableSources" class="message-status">部分参考资料已失效或不可访问</p>
              </div>
            </div>
          </div>
        </template>
      </div>
      <form class="composer" @submit.prevent="submit">
        <label class="sr-only" for="chat-input">问题</label>
        <textarea
          id="chat-input"
          ref="input"
          v-model="question"
          rows="2"
          :maxlength="chatInputMaxChars"
          placeholder="继续提问，或描述设备故障…"
          @keydown="keydown"
          @compositionstart="composing = true"
          @compositionend="composing = false"
        />
        <div class="composer-tools">
          <RouterLink v-if="productId" :to="{ name: 'product-detail', params: { workspaceId, productId } }"
            ><AppIcon name="box" />{{ productName || '当前产品' }}<AppIcon name="chevron"
          /></RouterLink>
        </div>
        <button
          v-if="busy"
          class="send stop primary compact-button"
          type="button"
          aria-label="停止回答"
          title="停止等待"
          @click="stop"
        >
          <span />
        </button>
        <button
          v-else
          class="send primary compact-button"
          type="submit"
          aria-label="发送"
          title="Enter 发送 · Shift+Enter 换行"
          :disabled="!question.trim() || blocked"
        >
          <AppIcon name="send" /><span class="send-label">发送</span>
        </button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.time-divider {
  display: block;
  text-align: center;
  color: var(--muted);
  font-size: 12px;
  margin: 8px 0 16px;
}
.chat-panel {
  display: flex;
  height: 100%;
  min-height: 0;
}
.chat-thread {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  gap: 12px;
  padding: 0 0 16px;
}
.message-list {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 20px;
  scrollbar-gutter: stable;
  scrollbar-width: thin;
  scrollbar-color: #bcc5d1 transparent;
  overscroll-behavior: contain;
}
.empty {
  min-height: 140px;
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
  color: var(--muted);
  gap: 18px;
}
.empty > svg {
  width: 32px;
  height: 32px;
  color: var(--primary);
}
.empty p {
  margin: 0;
  font-size: 18px;
  color: var(--text);
}
.suggestions {
  display: grid;
  gap: 8px;
  width: min(100%, 460px);
}
.suggestions button {
  justify-content: space-between;
  font-size: 13px;
  background: #fafafa;
  padding: 10px 12px;
}
.suggestions button > svg {
  width: 16px;
  height: 16px;
  color: var(--muted);
}
.message-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 32px;
}
.message-row.user {
  justify-content: flex-end;
}
.avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  background: #f0f4f8;
  border: 1px solid var(--border);
  border-radius: 6px;
}
.avatar img {
  width: 18px;
  height: 18px;
}
.message-content {
  min-width: 0;
  max-width: min(720px, calc(100% - 76px));
  width: fit-content;
  flex: 0 1 auto;
}
.user .message-content {
  flex: none;
  max-width: 82%;
}
.assistant-name {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  font-weight: 600;
  margin: 4px 0 8px;
}
.answer-card {
  min-width: 0;
}
.assistant .has-answer {
  padding: 12px 14px;
  background: #f3f6fa;
  border: 1px solid #e5eaf1;
  border-radius: 8px;
}
.message-bubble {
  overflow-wrap: anywhere;
  line-height: 1.75;
  font-size: 14px;
  color: var(--text);
}
.user .message-bubble {
  padding: 9px 12px;
  background: #edf3fc;
  border-radius: 6px;
}
.markdown :deep(> :first-child) {
  margin-top: 0;
}
.markdown :deep(> :last-child) {
  margin-bottom: 0;
}
.markdown :deep(p) {
  margin: 8px 0;
}
.markdown :deep(h1),
.markdown :deep(h2),
.markdown :deep(h3) {
  font-size: 15px;
  line-height: 1.6;
  margin: 16px 0 6px;
}
.markdown :deep(.numbered-heading::before) {
  content: attr(data-step) '. ';
  color: var(--muted);
}
.markdown :deep(ul),
.markdown :deep(ol) {
  padding-left: 22px;
}
.markdown :deep(pre) {
  max-width: 100%;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 12px;
  background: #f3f4f6;
  line-height: 1.6;
}
.markdown :deep(code) {
  font-family: Consolas, monospace;
  font-size: 0.9em;
  background: #eef0f3;
  padding: 2px 4px;
  border-radius: 3px;
}
.markdown :deep(pre code) {
  background: none;
  padding: 0;
}
.markdown :deep(table) {
  display: block;
  overflow: auto;
  max-width: 100%;
  border-collapse: collapse;
}
.markdown :deep(th),
.markdown :deep(td) {
  padding: 6px 10px;
  border: 1px solid var(--border);
}
.markdown :deep(blockquote) {
  margin: 12px 0;
  padding: 4px 12px;
  border-left: 3px solid #c4ccd7;
  color: var(--muted);
}
.markdown :deep(a) {
  text-decoration: underline;
}
.markdown :deep(.inline-citation) {
  display: inline;
  min-height: 0;
  padding: 0 2px;
  border: 0;
  background: transparent;
  color: var(--primary);
  font-size: inherit;
  vertical-align: baseline;
}
.streaming::after {
  content: '';
  display: inline-block;
  width: 5px;
  height: 13px;
  margin-left: 4px;
  background: var(--primary);
}
.thinking {
  display: flex;
  gap: 5px;
  padding: 12px 0;
}
.thinking i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #8a94a3;
  animation: pulse 1.2s infinite alternate;
}
.thinking i:nth-child(2) {
  animation-delay: 0.2s;
}
.thinking i:nth-child(3) {
  animation-delay: 0.4s;
}
@keyframes pulse {
  to {
    opacity: 0.3;
  }
}
@media (prefers-reduced-motion: reduce) {
  .thinking i {
    animation: none;
  }
}
.answer-footer {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-height: 28px;
  margin-top: 8px;
}
.answer-metadata {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 4px 16px;
  flex: 1;
  min-width: 0;
}
.sources {
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 12px;
  color: var(--muted);
}
.sources summary {
  padding: 6px 0;
  cursor: pointer;
}
.sources > details {
  padding-left: 12px;
}
.sources p {
  white-space: pre-wrap;
}
.answer-actions {
  display: flex;
  flex: none;
  margin-left: auto;
}
.answer-actions svg {
  width: 14px;
  height: 14px;
}
.message-status {
  color: var(--muted);
  font-size: 12px;
  margin: 4px 0;
}
.message-error {
  color: var(--danger);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.message-error button {
  margin-left: 6px;
  font-size: 12px;
}
.draft {
  border: 1px solid var(--border);
  border-left: 3px solid var(--primary);
  border-radius: 4px;
  padding: 12px;
  margin-top: 12px;
  background: white;
}
.draft header {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
}
.draft header span {
  font-size: 12px;
  color: #92610a;
}
.draft dl {
  display: grid;
  grid-template-columns: 46px minmax(0, 1fr);
  gap: 8px;
  font-size: 13px;
}
.draft dt,
.draft small {
  color: var(--muted);
}
.draft dd {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.draft-actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.ticket-result {
  font-size: 12px;
  color: var(--success);
  overflow-wrap: anywhere;
}
.composer {
  margin-inline: 20px;
  position: relative;
  flex-shrink: 0;
  border: 1px solid #cdd3dc;
  border-radius: 8px;
  background: #fafafa;
}
.composer:focus-within {
  border-color: var(--focus-ring);
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}
.composer textarea {
  display: block;
  width: 100%;
  height: 84px;
  min-height: 84px;
  max-height: 180px;
  padding: 12px 12px 40px;
  border: 0;
  resize: vertical;
  background: transparent;
  outline: none;
  box-shadow: none;
  line-height: 1.6;
  font-size: 14px;
}
.composer-tools {
  position: absolute;
  left: 8px;
  bottom: 8px;
  display: flex;
  gap: 8px;
  max-width: calc(100% - 100px);
}
.composer-tools a,
.composer-tools button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  height: 28px;
  padding: 4px 6px;
  color: var(--muted);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.composer-tools svg {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}
.send {
  position: absolute;
  right: 8px;
  bottom: 8px;
}
.send svg {
  width: 16px;
  height: 16px;
}
.stop span {
  display: block;
  width: 10px;
  height: 10px;
  background: white;
  border-radius: 2px;
}
@media (max-width: 640px) {
  .message-row {
    gap: 8px;
    margin-bottom: 20px;
  }
  .message-list {
    padding: 16px 12px;
  }
  .composer {
    margin-inline: 12px;
  }
  .message-content {
    max-width: calc(100% - 36px);
  }
  .assistant .has-answer {
    padding: 10px;
  }
  .composer textarea {
    font-size: 16px;
    height: 108px;
    padding-bottom: 50px;
  }
  .send {
    height: 44px;
    min-height: 44px;
  }
  .composer-tools {
    bottom: 12px;
  }
  .composer-tools a,
  .composer-tools button {
    height: 40px;
  }
  .send-label {
    display: none;
  }
}
</style>
