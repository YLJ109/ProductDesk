<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'
import { matchesKeyword } from '../utils/listFilter'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getWorkspaceUsage, listWorkspaces, type WorkspaceUsage } from '../api/workspaces'
import type { Workspace } from '../types/workspace'
import AppSelect from '../components/common/AppSelect.vue'
import AppIcon from '../components/common/AppIcon.vue'
import { requestError } from '../utils/requestError'

const keyword = ref('')

const route = useRoute(),
  router = useRouter()
const workspaceId = computed(() => String(route.params.workspaceId))
const spaces = ref<Workspace[]>([])
const spaceOptions = computed(() =>
  spaces.value
    .filter((item) => ['owner', 'admin'].includes(item.current_role || ''))
    .map((item) => ({ value: item.id, label: item.name })),
)
const provider = ref('')
const providerOptions = computed(() => [
  { value: '', label: '全部供应商' },
  ...Array.from(new Set(result.value?.groups.map((group) => group.provider) ?? [])).map((value) => ({
    value,
    label: value,
  })),
])
const filteredGroups = computed(() =>
  (result.value?.groups ?? []).filter(
    (group) =>
      matchesKeyword(keyword.value, group.model, group.provider) &&
      (!provider.value || group.provider === provider.value),
  ),
)
const period = ref('7')
const periods = [
  { value: '7', label: '最近 7 天' },
  { value: '30', label: '最近 30 天' },
]
const result = ref<WorkspaceUsage | null>(null)
const loading = ref(false),
  error = ref(''),
  spacesError = ref('')
let sequence = 0,
  disposed = false
async function load() {
  const current = ++sequence
  result.value = null
  error.value = ''
  loading.value = true
  try {
    const data = await getWorkspaceUsage(workspaceId.value, Number(period.value))
    if (!disposed && current === sequence) result.value = data
  } catch (cause) {
    if (!disposed && current === sequence) error.value = requestError(cause, '用量加载失败，请重试')
  } finally {
    if (!disposed && current === sequence) loading.value = false
  }
}
async function loadSpaces() {
  spacesError.value = ''
  try {
    const data = await listWorkspaces()
    if (!disposed) spaces.value = data
  } catch (cause) {
    if (!disposed) spacesError.value = requestError(cause, '空间列表加载失败')
  }
}
function selectSpace(value: string) {
  void router.push({ name: 'workspace-usage', params: { workspaceId: value } })
}
watch([workspaceId, period], load, { immediate: true })
onMounted(loadSpaces)
onBeforeUnmount(() => {
  disposed = true
  sequence++
})
</script>
<template>
  <section class="usage-page data-panel">
    <div class="filters list-filters">
      <div class="space-filter">
        <AppSelect
          :model-value="workspaceId"
          :options="spaceOptions"
          icon="grid"
          aria-label="工作空间"
          @change="selectSpace"
        />
      </div>
      <div class="period-filter"><AppSelect v-model="period" :options="periods" aria-label="统计范围" /></div>
      <TableSearch v-model="keyword" label="搜索模型或供应商" :disabled="loading" />
      <AppSelect v-model="provider" :options="providerOptions" aria-label="供应商筛选" :disabled="loading" />
      <button class="refresh-action" :disabled="loading" @click="load"><AppIcon name="refresh" />刷新</button>
    </div>
    <p v-if="spacesError" role="alert">{{ spacesError }} <button @click="loadSpaces">重试空间列表</button></p>
    <p v-if="error" role="alert">{{ error }} <button :disabled="loading" @click="load">重试</button></p>
    <p v-if="loading" role="status">正在读取用量…</p>
    <template v-if="result">
      <div v-if="filteredGroups.length" class="table-scroll" tabindex="0" aria-label="模型用量列表，可滚动">
        <table>
          <thead>
            <tr>
              <th>供应商 / 模型</th>
              <th>调用次数</th>
              <th>失败 / 停止</th>
              <th>已报告 token</th>
              <th>用量覆盖</th>
              <th>累计调用耗时</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="group in filteredGroups" :key="JSON.stringify([group.provider, group.model])">
              <td data-label="供应商 / 模型">
                <strong>{{ group.model }}</strong><small class="table-meta">{{ group.provider }}</small>
              </td>
              <td data-label="调用次数">{{ group.calls.toLocaleString() }}</td>
              <td data-label="失败 / 停止">{{ group.failed_calls }} / {{ group.stopped_calls }}</td>
              <td data-label="已报告 token">
                {{ group.reported_total_tokens === null ? '未知' : group.reported_total_tokens.toLocaleString() }}
              </td>
              <td data-label="用量覆盖">{{ group.known_usage_calls }} / {{ group.calls }} 次</td>
              <td data-label="累计调用耗时">
                {{ (group.total_duration_ms / 1000).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) }} 秒
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="empty" role="status">
        <AppIcon name="layers" />
        <p>{{ keyword || provider ? '没有符合筛选条件的调用记录' : '暂无调用记录' }}</p>
      </div>
    </template>
  </section>
</template>
<style scoped>
.usage-page {
  gap: var(--section-gap);
}
p {
  margin: 0;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.refresh-action {
  margin-left: auto;
}
.filters .space-filter {
  width: 240px;
}
.filters .period-filter {
  width: 160px;
}
small {
  display: block;
  margin-top: 4px;
}
td {
  overflow-wrap: anywhere;
  text-align: left;
}
.empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
}
@media (max-width: 640px) {
  .filters .space-filter {
    width: 100%;
  }
  .filters .period-filter {
    flex: 1;
    width: auto;
  }
  .usage-page td:last-child::before {
    display: block;
  }
}
</style>
