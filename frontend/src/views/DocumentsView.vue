<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'

import { isUnauthorizedRecovery } from '../api/http'
import ResourceActions from '../components/common/ResourceActions.vue'
import TablePagination from '../components/common/TablePagination.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useEventListener } from '@vueuse/core'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'
import { isAxiosError } from 'axios'
import { getCurrentUser } from '../api/auth'
import { listDocuments, renameDocument, deleteDocument } from '../api/documents'
import { listKnowledgeBases } from '../api/knowledgeBases'
import { listWorkspaceMembers } from '../api/workspaces'
import type { DocumentItem } from '../types/document'
import { requestError } from '../utils/requestError'
import AppIcon from '../components/common/AppIcon.vue'
import DocumentUploadDialog from '../components/knowledge/DocumentUploadDialog.vue'
import DocumentPreviewDialog from '../components/knowledge/DocumentPreviewDialog.vue'

const keyword = ref('')

const route = useRoute()
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
const workspaceId = computed(() => String(route.params.workspaceId ?? ''))
const knowledgeBaseId = computed(() => String(route.params.knowledgeBaseId ?? ''))
const name = ref('')
const rows = ref<DocumentItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const pages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const loading = ref(false)
const saving = ref(false)
const canUpload = ref(false)
const showUpload = ref(false)
const previewDocument = ref<DocumentItem | null>(null)
const error = ref('')
let generation = 0
let disposed = false

async function load(targetPage = page.value): Promise<void> {
  if (saving.value) return
  const sequence = ++generation
  const current = () => !disposed && sequence === generation
  const wid = workspaceId.value,
    kid = knowledgeBaseId.value
  loading.value = true
  error.value = ''
  canUpload.value = false
  rows.value = []
  total.value = 0
  name.value = ''
  try {
    const [result, bases, user, members] = await Promise.all([
      listDocuments(wid, kid, { page: targetPage, page_size: pageSize, q: keyword.value.trim() || undefined }),
      listKnowledgeBases(wid),
      getCurrentUser(),
      listWorkspaceMembers(wid).catch((cause: unknown) => {
        if (isAxiosError(cause) && cause.response?.status === 403) return []
        throw cause
      }),
    ])
    if (!current()) return
    rows.value = result.items
    total.value = result.total
    page.value = result.page
    name.value = bases.find((base) => base.id === kid)?.name ?? '文档'
    const role = members.find((member) => member.user_id === user.id)?.role
    canUpload.value = role === 'owner' || role === 'admin'
  } catch (cause) {
    if (current()) error.value = requestError(cause, '文档加载失败，请重试。')
  } finally {
    if (current()) loading.value = false
  }
}
function uploaded(): void {
  showUpload.value = false
  void load(1)
}
function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
function date(value: string): string {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('zh-CN')
}
function beforeUnload(event: BeforeUnloadEvent): void {
  if (saving.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}
useEventListener(window, 'beforeunload', beforeUnload) // 上传期间的离页保护，卸载时自动清理
watch(
  [workspaceId, knowledgeBaseId],
  () => {
    showUpload.value = false
    previewDocument.value = null
    page.value = 1
    void load(1)
  },
  { immediate: true },
)
watch(saving, (busy) => emit('busyChange', busy), { flush: 'sync' })
onBeforeRouteLeave(() => isUnauthorizedRecovery() || !saving.value)
onBeforeRouteUpdate(() => !saving.value)
onBeforeUnmount(() => {
  disposed = true
  generation++
  emit('busyChange', false)
})
</script>

<template>
  <section class="documents-page" :aria-busy="loading">
    <h1 class="sr-only">文档列表</h1>
    <div class="toolbar">
      <div class="location">
        <RouterLink :to="{ name: 'workspace-knowledge', params: { workspaceId } }">知识库</RouterLink
        ><span aria-hidden="true">/</span><strong>{{ name || '文档' }}</strong>
      </div>
      <TableSearch v-model="keyword" label="搜索文档名称" :disabled="loading || saving" @search="load(1)" />
      <div class="actions">
        <button :disabled="loading || saving" aria-label="刷新文档" @click="load()"><AppIcon name="refresh" /></button>
        <button v-if="canUpload" class="primary" :disabled="loading || saving" @click="showUpload = true">
          <AppIcon name="plus" />上传文档
        </button>
      </div>
    </div>
    <div class="panel data-panel">
      <div v-if="error" class="state error" role="alert">
        <p>{{ error }}</p>
        <button @click="load()">重试</button>
      </div>
      <p v-else-if="loading" class="state" role="status">正在加载…</p>
      <template v-else>
        <div class="table-scroll" tabindex="0" aria-label="表格数据，可滚动">
          <table>
            <thead>
              <tr>
                <th>文件名</th>
                <th>大小</th>
                <th>上传时间</th>
                <th class="table-actions-heading">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!rows.length">
                <td colspan="4" class="table-empty">{{ total ? '本页暂无文档' : '暂无文档' }}</td>
              </tr>
              <tr v-for="row in rows" :key="row.id">
                <td class="filename" data-label="文件名">
                  <span class="table-name"
                    ><AppIcon name="file" /><span>{{ row.display_name || row.filename }}</span></span
                  >
                </td>
                <td data-label="大小">{{ size(row.size_bytes) }}</td>
                <td data-label="上传时间">{{ date(row.created_at) }}</td>
                <td data-label="操作">
                  <button type="button" @click="previewDocument = row"><AppIcon name="book" />预览</button>
                  <ResourceActions
                    inline
                    v-if="canUpload"
                    :label="row.display_name || row.filename"
                    :max-length="255"
                    :suffix="row.filename.match(/\.[^.]+$/)?.[0] || ''"
                    :rename="(name) => renameDocument(workspaceId, knowledgeBaseId, row.id, name)"
                    :remove="() => deleteDocument(workspaceId, knowledgeBaseId, row.id)"
                    warning="文档将停止参与检索，正在运行的作业结果不会重新生效。"
                    @changed="load(1)"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <TablePagination
          :page="page"
          :total-pages="pages"
          :total="total"
          :disabled="loading || saving"
          @page-change="load"
        />
      </template>
    </div>
    <DocumentUploadDialog
      v-if="showUpload"
      :key="`${workspaceId}:${knowledgeBaseId}`"
      :workspace-id="workspaceId"
      :knowledge-base-id="knowledgeBaseId"
      @close="showUpload = false"
      @busy-change="saving = $event"
      @uploaded="uploaded"
    />
    <DocumentPreviewDialog
      v-if="previewDocument"
      :key="`${workspaceId}:${knowledgeBaseId}:${previewDocument.id}`"
      :workspace-id="workspaceId"
      :knowledge-base-id="knowledgeBaseId"
      :document="previewDocument"
      :can-retry="canUpload"
      @close="previewDocument = null"
      @busy-change="saving = $event"
    />
  </section>
</template>

<style scoped>
.toolbar,
.actions,
.location {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.toolbar {
  justify-content: space-between;
}
.location {
  min-width: 0;
  overflow-wrap: anywhere;
}
.location strong {
  min-width: 0;
}
.location > span {
  color: #b5c0d0;
}
.location a {
  padding: 5px 9px;
  margin-left: -9px;
  border-radius: 7px;
  color: var(--muted);
  font-weight: 500;
}
.location a:hover {
  background: #eaf0fb;
  color: var(--primary);
}
.filename {
  overflow-wrap: anywhere;
}
@media (max-width: 640px) {
  :deep(.app-select) {
    max-width: 100%;
  }
}
</style>
