<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'

import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { isAxiosError } from 'axios'
import {
  listPlatformWorkspaces,
  listPlatformTasks,
  type PlatformWorkspace,
  type PlatformTask,
  type PlatformTaskKind,
} from '../api/platform'
import { requestError } from '../utils/requestError'
import PlatformNavigation from '../components/platform/PlatformNavigation.vue'
import AppIcon from '../components/common/AppIcon.vue'
import AppSelect from '../components/common/AppSelect.vue'
import TablePagination from '../components/common/TablePagination.vue'

import { listPlatformAudits, type PlatformAudit } from '../api/platform'

const keyword = ref('')

const route = useRoute()
const audits = computed(() => route.name === 'platform-audits')
const records = ref<PlatformAudit[]>([])
const actions: Record<string, string> = { 'platform.bootstrap': '初始化平台管理员', 'user.status': '变更账号状态' }
const tasks = computed(() => route.name === 'platform-tasks')
const kind = ref<PlatformTaskKind>('document')
const status = ref('')
const statusOptions = computed(() => [
  { value: '', label: audits.value ? '全部操作' : '全部状态' },
  ...Object.entries(
    audits.value
      ? actions
      : tasks.value
        ? kind.value === 'document'
          ? { queued: '排队中', running: '执行中', succeeded: '成功', failed: '失败' }
          : {
              pending: '待执行',
              running: '执行中',
              waiting: '等待确认',
              completed: '已完成',
              failed: '失败',
              cancelled: '已取消',
              expired: '已过期',
            }
        : { active: '启用', archived: '已归档' },
  ).map(([value, label]) => ({ value, label })),
])
const options = [
  { value: 'document' as const, label: '资料处理' },
  { value: 'agent' as const, label: '助手执行' },
]
const workspaces = ref<PlatformWorkspace[]>([])
const runs = ref<PlatformTask[]>([])
const page = ref(1),
  total = ref(0),
  loading = ref(false),
  forbidden = ref(false),
  error = ref('')
const pages = computed(() => Math.max(1, Math.ceil(total.value / 20)))
const labels: Record<string, string> = {
  active: '启用',
  archived: '已归档',
  disabled: '停用',
  queued: '排队中',
  pending: '待执行',
  running: '执行中',
  waiting: '等待确认',
  succeeded: '成功',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消',
  expired: '已过期',
}
let sequence = 0
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short' })
function time(value: string) {
  return dateFormat.format(new Date(value))
}
// 切换分类时清空旧数据，并丢弃晚到的旧请求。
async function load(next = page.value) {
  const current = ++sequence
  page.value = next
  workspaces.value = []
  runs.value = []
  records.value = []
  total.value = 0
  loading.value = true
  error.value = ''
  forbidden.value = false
  try {
    if (audits.value) {
      const result = await listPlatformAudits(next, keyword.value.trim(), status.value)
      if (current !== sequence) return
      records.value = result.items
      total.value = result.total
    } else if (tasks.value) {
      const result = await listPlatformTasks(kind.value, next, keyword.value.trim(), status.value)
      if (current !== sequence) return
      runs.value = result.items
      total.value = result.total
    } else {
      const result = await listPlatformWorkspaces(next, keyword.value.trim(), status.value)
      if (current !== sequence) return
      workspaces.value = result.items
      total.value = result.total
    }
  } catch (cause) {
    if (current !== sequence) return
    forbidden.value = isAxiosError(cause) && cause.response?.status === 403
    error.value = forbidden.value ? '此页面仅限平台管理员访问。' : requestError(cause, '列表加载失败，请重试')
  } finally {
    if (current === sequence) loading.value = false
  }
}
watch(
  [tasks, audits, kind],
  () => {
    status.value = ''
    keyword.value = ''
    void load(1)
  },
  { immediate: true },
)
onBeforeUnmount(() => sequence++)
</script>
<template>
  <section class="platform-metadata data-panel">
    <PlatformNavigation />
    <header class="page-toolbar list-filters">
      <AppSelect v-if="tasks && !forbidden" v-model="kind" :options="options" aria-label="任务类别" />
      <TableSearch
        v-model="keyword"
        :label="audits ? '搜索原因或账号标识' : tasks ? '搜索任务或空间标识' : '搜索空间名称或标识'"
        :disabled="loading"
        @search="load(1)"
      />
      <AppSelect
        v-model="status"
        :options="statusOptions"
        :aria-label="audits ? '操作类型' : '状态筛选'"
        :disabled="loading"
        @change="load(1)"
      />
      <button :disabled="loading" @click="load()"><AppIcon name="refresh" />刷新</button>
    </header>
    <p v-if="loading" role="status">正在加载…</p>
    <p v-if="error" role="alert">
      {{ error }} <button v-if="!forbidden" :disabled="loading" @click="load()">重试</button>
    </p>
    <template v-if="!forbidden">
      <div class="table-scroll">
        <table v-if="audits" class="audit-table">
          <thead>
            <tr>
              <th>操作时间</th>
              <th>操作</th>
              <th>操作者标识</th>
              <th>目标账号标识</th>
              <th>操作原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="record in records" :key="record.id">
              <td data-label="操作时间">{{ time(record.created_at) }}</td>
              <td data-label="操作">{{ actions[record.action] ?? record.action }}</td>
              <td data-label="操作者标识">{{ record.actor_id ?? '系统初始化' }}</td>
              <td data-label="目标账号标识">{{ record.target_user_id }}</td>
              <td data-label="操作原因">{{ record.reason }}</td>
            </tr>
            <tr v-if="!loading && !error && !records.length">
              <td colspan="5" class="muted">暂无操作审计记录</td>
            </tr>
          </tbody>
        </table>
        <table v-else-if="tasks">
          <thead>
            <tr>
              <th>任务标识</th>
              <th>所属空间标识</th>
              <th>状态</th>
              <th>创建时间</th>
              <th>更新时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="run in runs" :key="run.id">
              <td data-label="任务标识">{{ run.id }}</td>
              <td data-label="所属空间标识">{{ run.workspace_id }}</td>
              <td data-label="状态">
                <span class="badge">{{ labels[run.status] ?? run.status }}</span>
              </td>
              <td data-label="创建时间">{{ time(run.created_at) }}</td>
              <td data-label="更新时间">{{ time(run.updated_at) }}</td>
            </tr>
            <tr v-if="!loading && !error && !runs.length">
              <td colspan="5" class="muted">暂无{{ kind === 'document' ? '资料处理' : '助手执行' }}任务</td>
            </tr>
          </tbody>
        </table>
        <table v-else>
          <thead>
            <tr>
              <th>空间名称</th>
              <th>所有者标识</th>
              <th>状态</th>
              <th>创建时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="space in workspaces" :key="space.id">
              <td data-label="空间名称">
                <strong>{{ space.name }}</strong><small class="table-meta">{{ space.id }}</small>
              </td>
              <td data-label="所有者标识">{{ space.owner_id }}</td>
              <td data-label="状态">
                <span class="badge">{{ labels[space.status] ?? space.status }}</span>
              </td>
              <td data-label="创建时间">{{ time(space.created_at) }}</td>
            </tr>
            <tr v-if="!loading && !error && !workspaces.length">
              <td colspan="4" class="muted">暂无空间</td>
            </tr>
          </tbody>
        </table>
      </div>
      <TablePagination
        :page="page"
        :total-pages="pages"
        :total="total"
        :disabled="loading || !!error"
        @page-change="load"
      />
    </template>
  </section>
</template>
<style scoped>
.platform-metadata {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  gap: var(--section-gap);
}
p {
  margin: 0;
}
.table-scroll {
  flex: 1;
  min-width: 0;
  overflow: auto;
}
td {
  overflow-wrap: anywhere;
}
small {
  display: block;
  margin-top: 4px;
}
@media (max-width: 640px) {
  .audit-table td {
    text-align: left;
  }
  .audit-table td:nth-child(3),
  .audit-table td:nth-child(4) {
    grid-column: 1 / -1;
  }
  .audit-table td:last-child::before {
    display: block;
  }
}
</style>
