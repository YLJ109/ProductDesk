<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useDocumentVisibility, useTimeoutFn } from '@vueuse/core'
import { getParseJobForVersion, retryParseJob } from '../../api/jobs'
import type { JobRead } from '../../types/job'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import { getDocumentPreview, listDocumentVersions } from '../../api/documents'
import type { DocumentItem, DocumentPreviewResponse, DocumentStatus, DocumentVersion } from '../../types/document'
import { requestError } from '../../utils/requestError'
import AppDialog from '../common/AppDialog.vue'
import AppIcon from '../common/AppIcon.vue'
import AppSelect from '../common/AppSelect.vue'
import DocumentIndexStatus from './DocumentIndexStatus.vue'

const props = defineProps<{ workspaceId: string; knowledgeBaseId: string; document: DocumentItem; canRetry: boolean }>()
const emit = defineEmits<{ close: []; busyChange: [busy: boolean] }>()
const versions = ref<DocumentVersion[]>([])
const selectedVersion = ref('')
const preview = ref<DocumentPreviewResponse | null>(null)
const loadingVersions = ref(false)
const loadingContent = ref(false)
const error = ref('')
const job = ref<JobRead | null>(null)
const retrying = ref(false)
const indexRetrying = ref(false)
const busy = computed(() => retrying.value || indexRetrying.value)

function onIndexBusy(value: boolean): void {
  indexRetrying.value = value
  emit('busyChange', busy.value)
}
const visibility = useDocumentVisibility()
const jobLabels = { queued: '排队中', running: '正在解析', succeeded: '解析完成', failed: '解析失败' }
const taskMessage = computed(() => (job.value ? jobLabels[job.value.status] : ''))
const { start: schedulePoll, stop: stopPoll } = useTimeoutFn(
  () => {
    void refreshStatus(generation)
  },
  3000,
  { immediate: false },
)
let generation = 0 // 请求轮次，忽略关闭弹窗或切换版本后的迟到响应
const pendingStatus = new Set<number>() // 同一版本轮次最多一个状态请求
const markdown = new MarkdownIt({ html: true, linkify: false, breaks: true }) // 保留资料正文换行，输出统一过滤危险标签和属性
markdown.disable('image') // 暂未接入受控图片服务，不直接请求正文中的外部图片
const statusLabels: Record<DocumentStatus, string> = {
  uploaded: '已上传',
  parsing: '处理中',
  chunking: '切分中',
  embedding: '向量化中',
  ready: '索引就绪',
  published: '已发布',
  failed: '处理失败',
}
const options = computed(() =>
  versions.value.map((version, index) => ({
    value: version.id,
    label: `${index === 0 ? '最新版本 · ' : ''}${new Date(version.created_at).toLocaleString('zh-CN')} · ${statusLabels[version.status]}`,
  })),
)
const previewPage = ref(1)
const previewPageSize = 16_000 // 只限制单次渲染量，不改变保存的正文
const previewParts = computed(() => {
  const parts: { block: number; start: number; end: number }[] = []
  preview.value?.content.blocks.forEach((block, index) => {
    for (let start = 0; start < block.text.length;) {
      let end = Math.min(start + previewPageSize, block.text.length)
      if (end < block.text.length) {
        const paragraph = block.text.lastIndexOf('\n\n', end)
        if (paragraph > start + previewPageSize / 2) end = paragraph + 2
        const code = block.text.charCodeAt(end)
        if (code >= 0xdc00 && code <= 0xdfff) end-- // 不拆开 emoji 的代理对
      }
      parts.push({ block: index, start, end })
      start = end
    }
  })
  return parts
})
const blocks = computed(() => {
  const part = previewParts.value[previewPage.value - 1]
  const block = part && preview.value?.content.blocks[part.block]
  return block
    ? [
        {
          page: block.page_number,
          html: DOMPurify.sanitize(markdown.render(block.text.slice(part.start, part.end)), {
            ALLOWED_TAGS: [
              'p',
              'br',
              'hr',
              'h1',
              'h2',
              'h3',
              'h4',
              'h5',
              'h6',
              'strong',
              'em',
              's',
              'ul',
              'ol',
              'li',
              'blockquote',
              'pre',
              'code',
              'table',
              'thead',
              'tbody',
              'tfoot',
              'tr',
              'th',
              'td',
              'a',
            ],
            ALLOWED_ATTR: ['href', 'title', 'colspan', 'rowspan', 'start'],
            ALLOW_DATA_ATTR: false,
            ALLOW_ARIA_ATTR: false,
          }),
        },
      ]
    : []
})
watch(preview, () => {
  previewPage.value = 1
})

async function loadVersions(): Promise<void> {
  const sequence = ++generation
  stopPoll()
  job.value = null
  loadingVersions.value = true
  loadingContent.value = false
  error.value = ''
  preview.value = null
  versions.value = []
  selectedVersion.value = ''
  try {
    const result = await listDocumentVersions(props.workspaceId, props.knowledgeBaseId, props.document.id)
    if (sequence !== generation) return
    versions.value = result
    selectedVersion.value = result[0]?.id ?? ''
  } catch (cause) {
    if (sequence === generation) error.value = requestError(cause, '版本列表加载失败，请重试。')
  } finally {
    if (sequence === generation) loadingVersions.value = false
  }
}

async function loadContent(): Promise<void> {
  stopPoll()
  const sequence = ++generation
  preview.value = null
  job.value = null
  error.value = ''
  if (!selectedVersion.value) return
  loadingContent.value = true
  await refreshStatus(sequence)
}

async function refreshStatus(sequence: number): Promise<void> {
  if (sequence !== generation || !selectedVersion.value || pendingStatus.has(sequence)) return
  pendingStatus.add(sequence)
  try {
    const result = await getParseJobForVersion(props.workspaceId, selectedVersion.value)
    if (sequence !== generation) return
    job.value = result
    error.value = ''
    if (result.status === 'succeeded' && !preview.value) {
      const content = await getDocumentPreview(
        props.workspaceId,
        props.knowledgeBaseId,
        props.document.id,
        selectedVersion.value,
      )
      if (sequence === generation) preview.value = content
    }
    if (sequence === generation && ['queued', 'running'].includes(result.status) && visibility.value === 'visible') {
      schedulePoll() // 本次请求完成后再计时，避免轮询请求重叠
    }
  } catch (cause) {
    if (sequence === generation) {
      preview.value = null
      error.value = requestError(cause, '任务或正文加载失败，请重试。')
      stopPoll() // 错误后停止自动请求，等待用户重试
    }
  } finally {
    pendingStatus.delete(sequence)
    if (sequence === generation) loadingContent.value = false
  }
}

async function retry(): Promise<void> {
  if (!props.canRetry || retrying.value || job.value?.status !== 'failed') return
  const sequence = generation
  const jobId = job.value.id
  stopPoll()
  retrying.value = true
  error.value = ''
  emit('busyChange', true)
  try {
    const result = await retryParseJob(props.workspaceId, jobId)
    if (sequence !== generation) return
    job.value = result
    preview.value = null
    if (visibility.value === 'visible') schedulePoll()
  } catch (cause) {
    if (sequence === generation) error.value = requestError(cause, '重新解析失败，请刷新后重试。')
  } finally {
    retrying.value = false
    emit('busyChange', false)
  }
}

watch(visibility, (value) => {
  if (value !== 'visible') stopPoll()
  else if (
    !loadingVersions.value &&
    !loadingContent.value &&
    !retrying.value &&
    job.value &&
    ['queued', 'running'].includes(job.value.status)
  ) {
    stopPoll()
    void refreshStatus(generation)
  }
})

watch(selectedVersion, () => {
  if (selectedVersion.value) void loadContent()
})
watch(
  () => [props.workspaceId, props.knowledgeBaseId, props.document.id],
  () => void loadVersions(),
  { immediate: true },
)
onBeforeUnmount(() => {
  generation++
  stopPoll()
  emit('busyChange', false)
})
</script>

<template>
  <AppDialog
    open
    wide
    contained
    :title="document.display_name || document.filename"
    :busy="busy"
    @close="$emit('close')"
  >
    <div class="preview-toolbar">
      <AppSelect
        v-model="selectedVersion"
        :options="options"
        :disabled="loadingVersions || busy || !versions.length"
        placeholder="暂无版本"
        aria-label="预览版本"
      />
      <button
        type="button"
        :disabled="loadingVersions || loadingContent || busy"
        aria-label="刷新预览"
        @click="loadVersions"
      >
        <AppIcon name="refresh" />
      </button>
    </div>
    <div
      v-if="job && job.status !== 'succeeded'"
      class="task-status"
      :class="{ failed: job.status === 'failed' }"
      role="status"
    >
      <span
        >{{ taskMessage }}<span v-if="job.status === 'running' && job.progress > 0"> · {{ job.progress }}%</span></span
      >
      <span class="attempt">已执行 {{ job.attempt }} 次</span>
      <button v-if="job.status === 'failed' && canRetry" type="button" :disabled="retrying" @click="retry">
        <AppIcon name="refresh" />{{ retrying ? '正在提交…' : '重新解析' }}
      </button>
    </div>
    <DocumentIndexStatus
      v-if="job?.status === 'succeeded' && selectedVersion"
      :key="selectedVersion"
      :workspace-id="workspaceId"
      :version-id="selectedVersion"
      :can-retry="canRetry"
      @busy-change="onIndexBusy"
    />
    <nav v-if="previewParts.length > 1" class="pagination" aria-label="正文分段预览">
      <button type="button" :disabled="previewPage <= 1" @click="previewPage--">上一段</button>
      <span>正文 {{ previewPage }} / {{ previewParts.length }} 段</span>
      <button type="button" :disabled="previewPage >= previewParts.length" @click="previewPage++">下一段</button>
    </nav>
    <div class="preview-body" :aria-busy="loadingVersions || loadingContent" tabindex="0" aria-label="文档预览正文">
      <p v-if="loadingVersions || loadingContent" class="preview-state" role="status">正在加载…</p>
      <div v-else-if="error" class="preview-state preview-error" role="alert">
        <p>{{ error }}</p>
        <button type="button" @click="selectedVersion ? loadContent() : loadVersions()">重试</button>
      </div>
      <p v-else-if="job && ['queued', 'running'].includes(job.status)" class="preview-state" role="status">
        {{ taskMessage }}…
      </p>
      <p v-else-if="job?.status === 'failed'" class="preview-state preview-error">
        {{ job.error_code === 'parse_timeout' ? '解析任务长时间未响应，已结束。' : '解析失败，暂无正文。' }}
      </p>
      <p v-else-if="!versions.length" class="preview-state">暂无版本</p>
      <article v-else-if="preview" class="markdown-body">
        <section v-for="(block, index) in blocks" :key="index">
          <p v-if="block.page !== null" class="page-number">第 {{ block.page }} 页</p>
          <div v-html="block.html" />
        </section>
      </article>
    </div>
  </AppDialog>
</template>

<style scoped>
.task-status {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin: -4px 0 14px;
  padding: 10px 14px;
  border-radius: 8px;
  background: #edf4ff;
  color: #2459c4;
  font-size: 14px;
}
.task-status.failed {
  background: #fff4f2;
  color: #b33b2e;
}
.task-status .attempt {
  color: var(--muted, #64748b);
}
.task-status button {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.preview-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
.preview-toolbar :deep(.app-select) {
  flex: 1;
  min-width: 0;
}
.preview-toolbar button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.preview-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--border, #e2e8f0);
  border-radius: 10px;
  background: #fff;
  scrollbar-width: thin;
  scrollbar-color: #b8c7df #f4f7fb;
}
.preview-body::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}
.preview-body::-webkit-scrollbar-thumb {
  background: #b8c7df;
  border: 2px solid #f4f7fb;
  border-radius: 8px;
}
.preview-body::-webkit-scrollbar-track {
  background: #f4f7fb;
}
.preview-state {
  display: flex;
  min-height: 200px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin: 0;
  padding: 24px;
  color: var(--muted, #64748b);
  text-align: center;
}
.preview-state p {
  margin: 0;
}
.preview-error {
  color: #b91c1c;
}
.markdown-body {
  padding: 16px 20px;
  line-height: 1.8;
  overflow-wrap: anywhere;
  color: #263449;
}
.page-number {
  color: var(--muted, #64748b);
  font-size: 12px;
}
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3) {
  line-height: 1.4;
  color: #172033;
  margin: 1.2em 0 0.6em;
}
.markdown-body :deep(h1) {
  font-size: 25px;
}
.markdown-body :deep(h2) {
  font-size: 21px;
}
.markdown-body :deep(h3) {
  font-size: 18px;
}
.markdown-body :deep(p) {
  margin: 0.7em 0;
}
.markdown-body :deep(pre) {
  padding: 16px;
  background: #f4f7fb;
  border-radius: 8px;
  overflow: auto;
}
.markdown-body :deep(code) {
  font-family: Consolas, monospace;
  background: #f4f7fb;
  border-radius: 4px;
  padding: 2px 4px;
}
.markdown-body :deep(pre code) {
  padding: 0;
}
.markdown-body :deep(blockquote) {
  margin: 16px 0;
  padding: 4px 16px;
  border-left: 3px solid #a8bfe9;
  color: #64748b;
}
.markdown-body :deep(table) {
  display: block;
  width: 100%;
  overflow: auto;
  border-collapse: collapse;
  margin: 16px 0;
}
.markdown-body :deep(th),
.markdown-body :deep(td) {
  padding: 10px 14px;
  border: 1px solid #e2e8f0;
  text-align: left;
}
.markdown-body :deep(th) {
  background: #f4f7fb;
}
.markdown-body :deep(a) {
  color: var(--primary, #2459c4);
  text-decoration: underline;
}
@media (max-width: 640px) {
  .markdown-body {
    padding: 16px;
  }
}
</style>
