<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'
import { matchesKeyword } from '../utils/listFilter'
import { isUnauthorizedRecovery } from '../api/http'
import ResourceActions from '../components/common/ResourceActions.vue'
import TablePagination from '../components/common/TablePagination.vue'
import AppSelect from '../components/common/AppSelect.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { getCurrentUser } from '../api/auth'
import { listKnowledgeBases, renameKnowledgeBase, deleteKnowledgeBase } from '../api/knowledgeBases'
import { listWorkspaces, listWorkspaceMembers } from '../api/workspaces'
import type { KnowledgeBase } from '../types/knowledgeBase'
import type { Workspace } from '../types/workspace'
import { requestError } from '../utils/requestError'
import AppIcon from '../components/common/AppIcon.vue'
import KnowledgeBaseCreateDialog from '../components/knowledge/KnowledgeBaseCreateDialog.vue'

const keyword = ref('')

const route = useRoute()
const router = useRouter()
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
const spaces = ref<Workspace[]>([])
const rows = ref<KnowledgeBase[]>([])
const page = ref(1)
const pageSize = 10
const visibility = ref('')
const filteredRows = computed(() =>
  rows.value.filter(
    (row) => matchesKeyword(keyword.value, row.name) && (!visibility.value || row.visibility === visibility.value),
  ),
)
watch([keyword, visibility], () => {
  page.value = 1
})
const pages = computed(() => Math.max(1, Math.ceil(filteredRows.value.length / pageSize)))
const visibleRows = computed(() => filteredRows.value.slice((page.value - 1) * pageSize, page.value * pageSize))
function changePage(value: number): void {
  if (!loading.value && !saving.value) page.value = Math.max(1, Math.min(value, pages.value))
}
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const showCreate = ref(false)
const canCreate = ref(false)
const workspaceId = computed(() => (typeof route.params.workspaceId === 'string' ? route.params.workspaceId : ''))
const validSpace = computed(() => spaces.value.some((space) => space.id === workspaceId.value))
let generation = 0
let disposed = false

async function load(): Promise<void> {
  if (saving.value) return
  const request = ++generation
  const current = () => !disposed && request === generation
  loading.value = true
  error.value = ''
  rows.value = []
  canCreate.value = false
  showCreate.value = false
  const id = workspaceId.value
  try {
    const [workspaces, user] = await Promise.all([listWorkspaces(), getCurrentUser()])
    if (!current()) return
    spaces.value = workspaces
    if (!id) {
      if (workspaces[0])
        await router.replace({ name: 'workspace-knowledge', params: { workspaceId: workspaces[0].id } })
      return
    }
    if (!workspaces.some((space) => space.id === id)) {
      error.value = '工作空间不存在或不可访问，请选择其他空间。'
      return
    }
    const [items, members] = await Promise.all([
      listKnowledgeBases(id),
      listWorkspaceMembers(id).catch((cause: unknown) => {
        // 普通成员可读取知识库，但成员管理接口会返回 403。
        if (isAxiosError(cause) && cause.response?.status === 403) return []
        throw cause
      }),
    ])
    if (!current()) return
    rows.value = items
    page.value = Math.min(page.value, pages.value)
    const role = members.find((member) => member.user_id === user.id)?.role
    canCreate.value = role === 'owner' || role === 'admin'
  } catch (cause) {
    if (current()) error.value = requestError(cause, '知识库加载失败，请重试。')
  } finally {
    if (current()) loading.value = false
  }
}
async function selectSpace(id: string): Promise<void> {
  if (!saving.value && id !== workspaceId.value)
    await router.push({ name: 'workspace-knowledge', params: { workspaceId: id } })
}
function created(): void {
  showCreate.value = false
  page.value = 1
  void load()
}
function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
}
watch(
  workspaceId,
  () => {
    page.value = 1
    void load()
  },
  { immediate: true },
)
watch(saving, (value) => emit('busyChange', value))
onBeforeRouteLeave(() => isUnauthorizedRecovery() || !saving.value)
onBeforeRouteUpdate(() => !saving.value)
onBeforeUnmount(() => {
  disposed = true
  generation++
  emit('busyChange', false)
})
</script>

<template>
  <section class="knowledge-page" :aria-busy="loading">
    <h1 class="sr-only">知识库</h1>
    <div class="toolbar">
      <div class="space-control">
        <label class="sr-only" for="knowledge-workspace">选择工作空间</label>
        <AppSelect
          id="knowledge-workspace"
          :model-value="workspaceId"
          :options="spaces.map((space) => ({ value: space.id, label: space.name }))"
          placeholder="请选择工作空间"
          :disabled="saving || !spaces.length"
          @change="selectSpace"
        />
      </div>
      <TableSearch v-model="keyword" label="搜索知识库名称" :disabled="loading || saving" />
      <AppSelect
        v-model="visibility"
        :options="[
          { value: '', label: '全部可见范围' },
          { value: 'workspace', label: '空间成员' },
          { value: 'managers', label: '仅管理员' },
        ]"
        aria-label="知识库可见范围"
        :disabled="loading || saving"
      />
      <div class="actions">
        <button :disabled="loading || saving" aria-label="刷新知识库" @click="load"><AppIcon name="refresh" /></button>
        <button v-if="canCreate && validSpace" class="primary" :disabled="loading || saving" @click="showCreate = true">
          <AppIcon name="plus" />创建知识库
        </button>
      </div>
    </div>
    <div class="panel data-panel">
      <div v-if="error" class="state error" role="alert">
        <p>{{ error }}</p>
        <button :disabled="loading" @click="load">重试</button>
      </div>
      <p v-else-if="loading" class="state" role="status">正在加载…</p>
      <div v-else-if="!spaces.length" class="state">
        <p>你还没有加入工作空间。</p>
        <RouterLink :to="{ name: 'products' }">创建工作空间</RouterLink>
      </div>
      <div v-else class="table-scroll" tabindex="0" aria-label="表格数据，可滚动">
        <table>
          <thead>
            <tr>
              <th scope="col">知识库名称</th>
              <th scope="col">可见范围</th>
              <th scope="col">更新时间</th>
              <th scope="col" class="table-actions-heading">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!filteredRows.length">
              <td colspan="4" class="table-empty">暂无可见知识库</td>
            </tr>
            <tr v-for="row in visibleRows" :key="row.id">
              <td data-label="知识库名称">
                <RouterLink
                  class="table-name"
                  :to="{ name: 'knowledge-documents', params: { workspaceId, knowledgeBaseId: row.id } }"
                  ><AppIcon name="book" />{{ row.name }}</RouterLink
                >
              </td>
              <td data-label="可见范围">
                <span class="badge" :class="row.visibility">{{
                  row.visibility === 'managers' ? '仅管理员' : '空间成员'
                }}</span>
              </td>
              <td class="table-meta" data-label="更新时间">{{ formatDate(row.updated_at) }}</td>
              <td data-label="操作">
                <ResourceActions
                  inline
                  v-if="canCreate"
                  :label="row.name"
                  :rename="(name) => renameKnowledgeBase(workspaceId, row.id, name)"
                  :remove="() => deleteKnowledgeBase(workspaceId, row.id)"
                  warning="下属文档、对话及待确认执行将不可访问，正式售后单保留。"
                  @changed="load"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <TablePagination
        v-if="!error && !loading && spaces.length"
        :page="page"
        :total-pages="pages"
        :total="filteredRows.length"
        :disabled="saving"
        @page-change="changePage"
      />
    </div>
    <KnowledgeBaseCreateDialog
      v-if="showCreate && validSpace"
      :key="workspaceId"
      :workspace-id="workspaceId"
      @close="showCreate = false"
      @busy-change="saving = $event"
      @created="created"
    />
  </section>
</template>

<style scoped>
.toolbar,
.actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.toolbar {
  justify-content: space-between;
  flex-wrap: wrap;
}
.space-control {
  min-width: 0;
  max-width: 100%;
}
:deep(.app-select) {
  width: 240px;
  max-width: 100%;
}
@media (max-width: 640px) {
  :deep(.app-select) {
    max-width: 100%;
  }
}
</style>
