<script setup lang="ts">
import { onMounted, onBeforeUnmount, nextTick, ref } from 'vue'
import MarkdownIt from 'markdown-it'
import AppDialog from '../common/AppDialog.vue'
import { readSourceContext } from '../../api/knowledgeBases'
import { requestError } from '../../utils/requestError'
const props = defineProps<{ workspaceId: string; knowledgeBaseId: string; parentId: string; versionId: string }>()
const emit = defineEmits<{ close: [] }>()
const result = ref<Awaited<ReturnType<typeof readSourceContext>>>()
const error = ref('')
const loading = ref(false)
const controller = new AbortController()
const body = ref<HTMLElement>()
const md = new MarkdownIt({ html: false, linkify: false })
// 引用每次打开重新授权，旧版本失效时显示错误。
async function load() {
  loading.value = true
  error.value = ''
  try {
    result.value = await readSourceContext(
      props.workspaceId,
      props.knowledgeBaseId,
      props.parentId,
      props.versionId,
      controller.signal,
    )
    await nextTick()
    body.value?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'center' })
  } catch (cause) {
    if (!controller.signal.aborted) error.value = requestError(cause, '引用无法读取')
  } finally {
    loading.value = false
  }
}
onMounted(load)
onBeforeUnmount(() => controller.abort())
</script>
<template>
  <AppDialog open wide :title="result?.filename || '引用原文'" @close="emit('close')">
    <p v-if="loading" role="status">正在读取原文…</p>
    <p v-else-if="error" role="alert">{{ error }} <button @click="load">重试</button></p>
    <div v-else-if="result" ref="body" class="source-context">
      <p>版本：{{ result.version_id }}</p>
      <section v-for="part in result.sections" :key="part.id" :aria-current="part.id === parentId ? 'true' : undefined">
        <strong v-if="part.id === parentId">引用位置</strong>
        <h3 v-if="part.title">{{ part.title }}</h3>
        <article class="markdown" v-html="md.render(part.content)" />
      </section>
    </div>
  </AppDialog>
</template>
<style scoped>
.source-context {
  max-height: 65vh;
  overflow: auto;
}
.source-context > p {
  color: var(--muted);
  font-size: 12px;
}
.source-context section {
  padding: 16px;
  margin-top: 12px;
  border: 1px solid var(--border, #e0e7f1);
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.source-context section[aria-current='true'] {
  border-color: var(--primary);
  background: #f5f8ff;
}
.source-context strong {
  color: var(--primary);
  font-size: 13px;
}
.source-context article {
  line-height: 1.8;
}
.source-context :deep(pre),
.source-context :deep(table) {
  max-width: 100%;
  overflow: auto;
}
.source-context :deep(table) {
  display: block;
  border-collapse: collapse;
}
.source-context :deep(th),
.source-context :deep(td) {
  border: 1px solid var(--border);
  padding: 6px 10px;
}
.source-context :deep(pre) {
  padding: 12px;
  background: var(--surface-hover);
}
</style>
