<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useDocumentVisibility, useTimeoutFn } from '@vueuse/core'
import { isAxiosError } from 'axios'
import { getIndexJobForVersion, retryIndexJob } from '../../api/jobs'
import type { JobRead } from '../../types/job'
import { requestError } from '../../utils/requestError'
import AppIcon from '../common/AppIcon.vue'

const props = defineProps<{ workspaceId: string; versionId: string; canRetry: boolean }>()
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
const job = ref<JobRead | null>(null)
const loading = ref(false)
const retrying = ref(false)
const error = ref('')
const missing = ref(false)
const visibility = useDocumentVisibility()
const labels = { queued: '索引排队中', running: '正在建立索引', succeeded: '索引完成', failed: '索引失败' }
const pending = computed(() => job.value?.status === 'queued' || job.value?.status === 'running')
let generation = 0
const { start: schedulePoll, stop: stopPoll } = useTimeoutFn(() => void refresh(), 3000, { immediate: false })

async function refresh(): Promise<void> {
  if (loading.value || retrying.value) return
  const sequence = generation
  loading.value = true
  stopPoll()
  try {
    const result = await getIndexJobForVersion(props.workspaceId, props.versionId)
    if (sequence !== generation) return
    job.value = result
    missing.value = false
    error.value = ''
    if (pending.value && visibility.value === 'visible') schedulePoll()
  } catch (cause) {
    if (sequence !== generation) return
    job.value = null
    missing.value = isAxiosError(cause) && cause.response?.status === 404
    error.value = missing.value ? '' : requestError(cause, '索引状态加载失败，请刷新。')
  } finally {
    if (sequence === generation) loading.value = false
  }
}

async function retry(): Promise<void> {
  if (!props.canRetry || retrying.value || loading.value || job.value?.status !== 'failed') return
  const sequence = generation
  const jobId = job.value.id
  retrying.value = true
  error.value = ''
  stopPoll()
  emit('busyChange', true)
  try {
    const result = await retryIndexJob(props.workspaceId, jobId)
    if (sequence !== generation) return
    job.value = result
    if (visibility.value === 'visible') schedulePoll()
  } catch (cause) {
    if (sequence === generation) error.value = requestError(cause, '索引重试失败，请刷新状态。')
  } finally {
    if (sequence === generation) {
      retrying.value = false
      emit('busyChange', false)
    }
  }
}

watch(
  () => [props.workspaceId, props.versionId],
  () => {
    generation++ // 忽略切换版本后的迟到响应。
    stopPoll()
    job.value = null
    error.value = ''
    missing.value = false
    loading.value = false
    retrying.value = false
    emit('busyChange', false)
    void refresh()
  },
  { immediate: true },
)

watch(visibility, (value) => {
  if (value !== 'visible') stopPoll()
  else if (pending.value && !error.value) void refresh()
})

onBeforeUnmount(() => {
  generation++
  stopPoll()
  emit('busyChange', false)
})
</script>

<template>
  <section class="index-status" :class="{ failed: job?.status === 'failed' || error }" aria-label="索引状态">
    <div class="index-row">
      <span role="status">
        <template v-if="job">
          {{ labels[job.status] }}
          <span v-if="job.status === 'running' && job.progress > 0"> · {{ job.progress }}%</span>
        </template>
        <template v-else-if="loading">正在查询索引状态…</template>
        <template v-else-if="missing">未找到索引任务或无权访问，请刷新确认。</template>
        <template v-else>索引状态暂不可用</template>
      </span>
      <span v-if="job" class="attempt">已执行 {{ job.attempt }} 次</span>
      <div class="index-actions">
        <button type="button" :disabled="loading || retrying" aria-label="刷新索引状态" @click="refresh">
          <AppIcon name="refresh" />
        </button>
        <button
          v-if="job?.status === 'failed' && canRetry"
          type="button"
          :disabled="loading || retrying"
          @click="retry"
        >
          {{ retrying ? '正在提交…' : '重新索引' }}
        </button>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="job?.status === 'failed'">索引失败，已解析的正文仍可预览。管理员可以重新索引。</p>
    <p v-else-if="job?.status === 'succeeded'">此版本索引已完成；问答仅使用文档当前生效的已发布版本。</p>
    <p v-else-if="missing">旧资料可能尚未补建索引；此提示不表示索引成功。</p>
  </section>
</template>

<style scoped>
.index-status {
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid var(--border, #e2e8f0);
  border-radius: 10px;
  background: var(--surface, #fff);
  color: var(--primary, #2459c4);
  font-size: 14px;
}
.index-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.index-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}
.index-actions button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.attempt,
.index-status p {
  color: var(--muted, #64748b);
  font-size: 13px;
}
.index-status p {
  margin: 10px 0 0;
  line-height: 1.6;
}
.failed {
  border-color: #efc7c1;
  color: #b33b2e;
}
.failed p {
  color: inherit;
}
</style>
