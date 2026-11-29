<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import MarkdownIt from 'markdown-it'
import { streamKnowledgeBaseAnswer } from '../../api/knowledgeBases'
import type { KnowledgeBaseAnswerSource } from '../../types/knowledgeBase'
import AppDialog from '../common/AppDialog.vue'
import AppIcon from '../common/AppIcon.vue'

const props = defineProps<{ workspaceId: string; knowledgeBaseId: string }>()
const emit = defineEmits<{ close: [] }>()
const question = ref('')
const answer = ref('')
const sources = ref<KnowledgeBaseAnswerSource[]>([])
const busy = ref(false)
const status = ref('')
const error = ref('')
const output = ref<HTMLElement | null>(null)
const markdown = new MarkdownIt({ html: false, linkify: false })
markdown.disable('image')
const rendered = computed(() => markdown.render(answer.value))
let controller: AbortController | null = null
let generation = 0

function stop(): void {
  generation++ // 忽略取消后迟到的文字和错误
  controller?.abort()
  controller = null
  if (busy.value) status.value = '已停止，回答未完成'
  busy.value = false
}

function close(): void {
  stop()
  emit('close')
}

async function submit(): Promise<void> {
  const query = question.value.trim()
  if (!query || busy.value) return
  const sequence = ++generation
  const request = new AbortController()
  controller = request
  answer.value = ''
  sources.value = []
  error.value = ''
  status.value = '正在检索…'
  busy.value = true
  try {
    await streamKnowledgeBaseAnswer(props.workspaceId, props.knowledgeBaseId, { query, top_k: 5 }, {
      signal: request.signal,
      onSources(value) {
        if (sequence !== generation) return
        sources.value = value
        status.value = '正在生成…'
      },
      onText(text) {
        if (sequence !== generation) return
        const area = output.value
        const follow = !area || area.scrollHeight - area.scrollTop - area.clientHeight < 64
        answer.value += text
        if (follow) void nextTick(() => {
          if (sequence === generation && output.value) output.value.scrollTop = output.value.scrollHeight
        })
      },
    })
    if (sequence === generation) status.value = '回答完成'
  } catch (cause) {
    if (sequence !== generation) return
    answer.value = ''
    sources.value = []
    status.value = ''
    error.value = cause instanceof Error ? cause.message : '问答失败，请重试。'
  } finally {
    if (sequence === generation) {
      busy.value = false
      controller = null
    }
  }
}

onBeforeUnmount(stop)
</script>

<template>
  <AppDialog open wide title="知识库问答" @close="close">
    <div class="ask-layout">
      <div ref="output" class="answer-scroll" tabindex="0" aria-label="回答与参考资料">
        <p v-if="!answer && !busy && !error" class="empty">输入问题，查询当前知识库</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <article v-if="answer" class="markdown" v-html="rendered" />
        <p v-if="status" class="status" role="status">{{ status }}</p>
        <section v-if="sources.length" class="sources" aria-label="参考资料">
          <h3>参考资料</h3>
          <details v-for="source in sources" :key="source.id">
            <summary><span class="source-number">[{{ source.number }}]</span>{{ source.title || '正文片段' }}</summary>
            <p class="source-content">{{ source.content }}</p>
          </details>
        </section>
      </div>
      <form class="composer" @submit.prevent="submit">
        <label class="sr-only" for="knowledge-question">问题</label>
        <textarea id="knowledge-question" v-model="question" rows="3" maxlength="2000" :disabled="busy"
          placeholder="输入你的问题…" @keydown.ctrl.enter.prevent="submit" @keydown.meta.enter.prevent="submit" />
        <div class="composer-actions">
          <span class="count">{{ question.length }} / 2000</span>
          <button v-if="busy" type="button" @click="stop">停止生成</button>
          <button v-else class="primary" type="submit" :disabled="!question.trim()">
            <AppIcon name="arrow" />发送
          </button>
        </div>
      </form>
    </div>
  </AppDialog>
</template>

<style scoped>
.ask-layout { display: flex; flex-direction: column; gap: 18px; }
.answer-scroll { height: min(48dvh, 460px); min-height: 180px; overflow: auto; padding: 4px 12px 4px 0; }
.empty { display: grid; place-items: center; min-height: 160px; color: var(--muted); }
.status, .count { color: var(--muted); font-size: 13px; }
.error { color: #b91c1c; padding: 14px; background: #fff1f2; border-radius: 10px; }
.markdown { line-height: 1.8; overflow-wrap: anywhere; }
.markdown :deep(pre) { overflow: auto; padding: 14px; border-radius: 8px; background: #f3f6fb; }
.markdown :deep(table) { display: block; overflow: auto; width: 100%; }
.markdown :deep(th), .markdown :deep(td) { border: 1px solid #e2e8f0; padding: 8px 12px; }
.markdown :deep(a) { color: var(--primary); text-decoration: underline; }
.sources { margin-top: 22px; border-top: 1px solid #e2e8f0; padding-top: 12px; }
.sources h3 { font-size: 14px; margin: 0 0 10px; }
.sources details { border: 1px solid #e2e8f0; border-radius: 9px; margin-top: 8px; }
.sources summary { padding: 12px; cursor: pointer; overflow-wrap: anywhere; }
.source-number { color: var(--primary); margin-right: 10px; }
.source-content { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; padding: 0 14px 14px; line-height: 1.7; }
.composer { border-top: 1px solid #e2e8f0; padding-top: 16px; }
.composer textarea { display: block; width: 100%; box-sizing: border-box; resize: vertical; min-height: 82px; max-height: 160px; }
.composer-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 10px; }
.composer-actions button { display: inline-flex; align-items: center; gap: 8px; }
.primary { background: var(--primary); border-color: var(--primary); color: white; }
.answer-scroll { scrollbar-width: thin; scrollbar-color: #bac8df transparent; }
.answer-scroll::-webkit-scrollbar { width: 7px; }
.answer-scroll::-webkit-scrollbar-thumb { background: #bac8df; border-radius: 10px; }
@media (max-width: 640px) { .answer-scroll { height: 42dvh; } }
</style>
