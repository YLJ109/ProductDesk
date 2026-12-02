<script setup lang="ts">
import type { ExecutionTrace } from '../../types/conversation'

defineProps<{ trace?: ExecutionTrace; pending?: boolean }>()
const labels = {
  routing: '识别问题',
  model: '生成回答',
  tool: '执行工具',
  rewrite: '整理检索问题',
  retrieval: '检索资料',
  validation: '校验资料权限',
}
const states = { completed: '完成', failed: '失败', stopped: '中断' }
function duration(value: number): string {
  return value < 1000 ? `${value} 毫秒` : `${(value / 1000).toFixed(1)} 秒`
}
</script>

<template>
  <details v-if="trace?.steps.length" class="execution-summary">
    <summary>
      {{ pending ? '执行记录' : '执行详情' }} · {{ trace.steps.length }} 步
      <span v-if="!pending && trace.total_duration_ms != null"> · {{ duration(trace.total_duration_ms) }}</span>
    </summary>
    <ol>
      <li v-for="step in trace.steps" :key="step.sequence">
        <span>{{ labels[step.kind] }}</span>
        <span :class="{ 'execution-failed': step.status === 'failed' }">{{ states[step.status] }}</span>
        <span>{{ duration(step.duration_ms) }}</span>
      </li>
    </ol>
  </details>
</template>

<style scoped>
.execution-summary {
  margin: 0;
  color: var(--text-secondary, #64748b);
  font-size: 12px;
}
summary {
  padding: 6px 0;
  cursor: pointer;
  width: fit-content;
}
ol {
  padding: 0;
  margin: 8px 0 0;
  list-style: none;
  max-width: 360px;
}
li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 12px;
  padding: 4px 0;
}
.execution-failed {
  color: var(--danger, #dc2626);
}
</style>
