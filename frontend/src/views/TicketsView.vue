<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { listWorkspaces, listWorkspaceMembers } from '../api/workspaces'
import type { Workspace, WorkspaceMember } from '../types/workspace'
import { listTickets, readTicket, updateTicket, deleteTicket } from '../api/tickets'
import type { ManagedTicket } from '../api/tickets'
import { getCurrentUser } from '../api/auth'
import { requestError } from '../utils/requestError'
import TablePagination from '../components/common/TablePagination.vue'
import AppSelect from '../components/common/AppSelect.vue'
import ResourceActions from '../components/common/ResourceActions.vue'
import AppIcon from '../components/common/AppIcon.vue'
const route = useRoute(),
  router = useRouter()
const spaces = ref<Workspace[]>([]),
  rows = ref<ManagedTicket[]>([]),
  members = ref<WorkspaceMember[]>([])
const error = ref(''),
  loading = ref(false),
  saving = ref(false),
  userId = ref('')
const processingError = ref('')
const noteError = ref('')
const noteInput = ref<HTMLTextAreaElement | null>(null)
const detail = ref<ManagedTicket | null>(null),
  note = ref(''),
  assignee = ref(''),
  nextStatus = ref('')
const page = ref(1),
  total = ref(0),
  filter = ref('')
const id = computed(() => String(route.params.workspaceId || ''))
const manager = computed(() =>
  ['owner', 'admin'].includes(spaces.value.find((item) => item.id === id.value)?.current_role || ''),
)
const canProcess = computed(() => manager.value || detail.value?.assigned_to === userId.value)
const labels: Record<string, string> = { open: '待处理', processing: '处理中', closed: '已关闭' }
const transitions: Record<string, string[]> = {
  open: ['open', 'processing', 'closed'],
  processing: ['processing', 'closed'],
  closed: ['closed', 'processing'],
}
let disposed = false
let listRequest = 0
let detailRequest = 0
let initializeRequest = 0
const retryDetailId = ref('')
const retryTarget = ref<'initialize' | 'list' | 'detail'>('initialize')
// 同一空间内也可能有并发筛选，只接收最后一次列表请求。
async function load(): Promise<void> {
  const request = ++listRequest
  const scope = id.value
  const current = () => !disposed && request === listRequest && scope === id.value
  loading.value = true
  error.value = ''
  try {
    const result = await listTickets(scope, page.value, filter.value)
    if (current()) {
      rows.value = result.items
      total.value = result.total
    }
  } catch (cause) {
    if (current()) {
      retryTarget.value = 'list'
      error.value = requestError(cause, '工单加载失败')
    }
  } finally {
    if (current()) loading.value = false
  }
}
async function initialize(): Promise<void> {
  const request = ++initializeRequest
  const scope = id.value
  const current = () => !disposed && request === initializeRequest && scope === id.value
  try {
    const [items, user] = await Promise.all([listWorkspaces(), getCurrentUser()])
    if (!current()) return
    spaces.value = items
    userId.value = user.id
    if (!items.some((item) => item.id === id.value)) {
      if (items[0]) await router.replace({ name: 'workspace-tickets', params: { workspaceId: items[0].id } })
      return
    }
    if (manager.value) {
      const result = await listWorkspaceMembers(scope)
      if (!current()) return
      members.value = result
    }
    await load()
    if (!current()) return
    if (typeof route.query.ticketId === 'string') await open({ id: route.query.ticketId } as ManagedTicket)
  } catch (cause) {
    if (current()) {
      retryTarget.value = 'initialize'
      error.value = requestError(cause, '空间加载失败')
    }
  }
}
async function open(item: ManagedTicket): Promise<void> {
  const request = ++detailRequest
  error.value = ''
  processingError.value = ''
  noteError.value = ''
  retryDetailId.value = item.id
  const scope = id.value
  try {
    const result = await readTicket(scope, item.id)
    if (disposed || request !== detailRequest || scope !== id.value) return
    detail.value = result
    note.value = ''
    assignee.value = result.assigned_to || ''
    nextStatus.value = result.status
  } catch (cause) {
    if (!disposed && request === detailRequest && scope === id.value) {
      retryTarget.value = 'detail'
      error.value = requestError(cause, '详情加载失败')
    }
  }
}
function retryLoad(): void {
  if (retryTarget.value === 'initialize') void initialize()
  else if (retryTarget.value === 'detail' && retryDetailId.value)
    void open({ id: retryDetailId.value } as ManagedTicket)
  else void load()
}
function closeDetail(): void {
  detailRequest++
  retryDetailId.value = ''
  detail.value = null
}
async function renameSubject(subject: string): Promise<void> {
  if (!detail.value) return
  detail.value = await updateTicket(id.value, detail.value.id, { version: detail.value.version, subject })
  await load()
}
async function removeTicket(): Promise<void> {
  if (!detail.value) return
  await deleteTicket(id.value, detail.value.id, detail.value.version)
  closeDetail()
  await load()
}
async function submit(): Promise<void> {
  if (!detail.value || saving.value) return
  processingError.value = ''
  noteError.value = ''
  if (nextStatus.value !== detail.value.status && !note.value.trim()) {
    noteError.value = '变更状态时请填写处理说明'
    noteInput.value?.focus()
    return
  }
  saving.value = true
  error.value = ''
  try {
    await updateTicket(id.value, detail.value.id, {
      version: detail.value.version,
      status: nextStatus.value,
      note: note.value.trim(),
      ...(manager.value ? { assigned_to: assignee.value || null } : {}),
    })
    await open(detail.value)
    await load()
  } catch (cause) {
    processingError.value = requestError(cause, '提交失败，请刷新详情确认最新版本')
  } finally {
    saving.value = false
  }
}
watch([note, nextStatus], () => {
  noteError.value = ''
  processingError.value = ''
})
watch(id, () => {
  closeDetail()
  page.value = 1
  members.value = []
  void initialize()
})
watch(filter, () => {
  page.value = 1
  void load()
})
onMounted(initialize)
onBeforeUnmount(() => {
  disposed = true
  listRequest++
  detailRequest++
  initializeRequest++
})
onBeforeRouteLeave(() => !saving.value)
onBeforeRouteUpdate(() => !saving.value)
</script>
<template>
  <section class="tickets-page">
    <h1 class="sr-only">售后工单</h1>
    <div v-show="!detail" class="admin-toolbar">
      <div class="space-control">
        <AppSelect
          :model-value="id"
          :options="spaces.map((space) => ({ value: space.id, label: space.name }))"
          aria-label="工单工作空间"
          :disabled="saving"
          @change="(value) => router.push({ name: 'workspace-tickets', params: { workspaceId: value } })"
        />
      </div>
      <div class="toolbar-actions">
        <div class="status-filter">
          <AppSelect
            v-model="filter"
            :options="[
              { value: '', label: '全部状态' },
              ...Object.entries(labels).map(([value, label]) => ({ value, label })),
            ]"
            aria-label="工单状态"
          />
        </div>
        <button class="icon-button" aria-label="刷新工单" :disabled="loading" @click="load">
          <AppIcon name="refresh" />
        </button>
      </div>
    </div>
    <p v-if="error" class="feedback error" role="alert">
      {{ error }} <button :disabled="loading || saving" @click="retryLoad">重试</button>
    </p>
    <p v-if="loading" role="status">加载中…</p>
    <div v-show="!detail" class="panel data-panel">
      <div class="table-scroll" tabindex="0" aria-label="工单列表，可滚动">
        <table>
          <thead>
            <tr>
              <th>问题</th>
              <th>状态</th>
              <th>负责人</th>
              <th>创建时间</th>
              <th class="table-actions-heading">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in rows" :key="item.id">
              <td data-label="问题">{{ item.subject }}</td>
              <td data-label="状态">
                <span class="badge" :class="`status-${item.status}`">{{ labels[item.status] }}</span>
              </td>
              <td data-label="负责人">
                {{
                  members.find((member) => member.user_id === item.assigned_to)?.email ||
                  (item.assigned_to ? '已分配' : '未分配')
                }}
              </td>
              <td data-label="创建时间">{{ new Date(item.created_at).toLocaleString('zh-CN') }}</td>
              <td data-label="操作">
                <button @click="open(item)"><AppIcon name="arrow" />查看详情</button>
              </td>
            </tr>
            <tr v-if="!rows.length && !loading">
              <td colspan="5">暂无可访问的工单</td>
            </tr>
          </tbody>
        </table>
      </div>
      <TablePagination
        :page="page"
        :total-pages="Math.max(1, Math.ceil(total / 20))"
        :total="total"
        :disabled="loading"
        @page-change="
          (value) => {
            page = value
            load()
          }
        "
      />
    </div>
    <section v-if="detail" class="ticket-workspace" aria-label="工单详情">
      <header class="ticket-heading">
        <div class="ticket-heading-tools">
          <button class="quiet-button" :disabled="saving" @click="closeDetail">
            <AppIcon name="arrow" class="back-arrow" />返回列表
          </button>
          <div class="ticket-heading-actions">
            <ResourceActions
              v-if="canProcess"
              inline
              :label="detail.subject"
              :rename="renameSubject"
              :remove="manager ? removeTicket : undefined"
              warning="工单从列表移除，操作记录保留。"
            />
            <button class="icon-button" aria-label="刷新详情" title="刷新详情" :disabled="saving" @click="open(detail)">
              <AppIcon name="refresh" />
            </button>
          </div>
        </div>
        <div class="ticket-title">
          <span class="ticket-symbol"><AppIcon name="clipboard" /></span>
          <h2>{{ detail.subject }}</h2>
          <span class="badge" :class="`status-${detail.status}`">{{ labels[detail.status] }}</span>
        </div>
        <div class="ticket-meta">
          <span
            >创建于
            <time :datetime="detail.created_at">{{ new Date(detail.created_at).toLocaleString('zh-CN') }}</time></span
          >
          <span
            >负责人：{{
              members.find((member) => member.user_id === detail?.assigned_to)?.email ||
              (detail.assigned_to ? '已分配' : '未分配')
            }}</span
          >
        </div>
      </header>
      <div class="ticket-columns">
        <div class="ticket-activity">
          <section class="ticket-description">
            <h3><AppIcon name="file" />问题描述</h3>
            <p class="description">{{ detail.description }}</p>
          </section>
          <section class="ticket-history">
            <h3>
              <AppIcon name="chat" />处理记录<span class="muted">{{ detail.activities.length }}</span>
            </h3>
            <p v-if="!detail.activities.length" class="muted">暂无处理记录</p>
            <ol class="activity-timeline">
              <li v-for="item in detail.activities" :key="item.id">
                <div class="activity-meta">
                  <strong>{{ labels[item.status] }}</strong><time :datetime="item.created_at">{{
                    new Date(item.created_at).toLocaleString('zh-CN')
                  }}</time>
                </div>
                <p class="description">{{ item.note }}</p>
              </li>
            </ol>
          </section>
        </div>
        <aside class="ticket-properties">
          <h3><AppIcon name="settings" />处理工单</h3>
          <form v-if="canProcess" class="stacked-form" @submit.prevent="submit">
            <label v-if="manager"
              >负责人<AppSelect
                v-model="assignee"
                aria-label="负责人"
                :disabled="saving"
                :options="[
                  { value: '', label: '未分配' },
                  ...members.map((member) => ({ value: member.user_id, label: member.email })),
                ]"
            /></label>
            <label
              >状态<AppSelect
                v-model="nextStatus"
                aria-label="处理状态"
                :disabled="saving"
                :options="
                  (transitions[detail.status] || []).map((value) => ({ value, label: labels[value] || value }))
                "
            /></label>
            <label
              >处理说明<textarea
                v-model="note"
                ref="noteInput"
                aria-label="处理说明"
                :aria-invalid="!!noteError"
                :aria-describedby="noteError ? 'ticket-note-error' : undefined"
                maxlength="2000"
                rows="5"
                :disabled="saving"
                placeholder="变更状态时须填写说明"
              />
            </label>
            <p v-if="noteError" id="ticket-note-error" role="alert">{{ noteError }}</p>
            <p v-if="processingError" class="feedback error" role="alert">{{ processingError }}</p>
            <button class="primary" type="submit" :disabled="saving">
              <AppIcon name="check" />{{ saving ? '保存中…' : '保存处理' }}
            </button>
          </form>
          <p v-else class="muted">当前工单为只读</p>
        </aside>
      </div>
    </section>
  </section>
</template>
<style scoped>
.status-filter {
  width: 140px;
}
[role='alert'] {
  color: var(--danger);
}
.description {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
time {
  display: block;
  font-size: 12px;
  color: var(--muted);
  margin-top: 6px;
}
@media (max-width: 640px) {
  .status-filter {
    width: 112px;
  }
}
.ticket-workspace {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  width: 100%;
}
.ticket-heading {
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}
.ticket-heading-tools,
.ticket-heading-actions,
.ticket-title {
  display: flex;
  align-items: center;
  gap: 10px;
}
.ticket-heading-tools {
  justify-content: space-between;
  margin-bottom: 18px;
}
.back-arrow {
  transform: rotate(180deg);
}
.ticket-symbol {
  display: grid;
  place-items: center;
  flex: 0 0 40px;
  height: 40px;
  color: var(--primary);
  background: var(--primary-soft);
  border-radius: var(--radius-card);
}
.ticket-title {
  align-items: flex-start;
  gap: 12px;
}
.ticket-title .badge {
  margin-top: 4px;
}
.ticket-title h2 {
  min-width: 0;
  margin: 0;
  font-size: 20px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.ticket-title .badge {
  flex-shrink: 0;
}
.ticket-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 20px;
  margin: 8px 0 0 52px;
  color: var(--muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.ticket-meta time {
  display: inline;
  margin: 0;
}
.ticket-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 24px;
  flex: 1;
  min-height: 0;
  overflow: auto;
  align-items: start;
}
.ticket-activity {
  min-width: 0;
  display: grid;
  gap: 24px;
}
.ticket-description,
.ticket-history {
  padding: 0 0 24px;
  border-bottom: 1px solid var(--border);
}
.ticket-history {
  border-bottom: 0;
  padding: 0 4px 24px;
}
.ticket-description {
  padding: 20px;
  background: var(--surface-hover);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
}
.ticket-properties {
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  background: var(--surface-hover);
  padding: 20px;
}
.ticket-workspace h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  margin: 0 0 12px;
}
.ticket-workspace h3 svg {
  width: 16px;
  height: 16px;
  color: var(--muted);
}
.ticket-description .description {
  margin: 0;
  line-height: 1.75;
}
.activity-timeline {
  list-style: none;
  padding: 0 0 0 18px;
  margin: 0 0 0 5px;
  border-left: 1px solid var(--border);
}
.activity-timeline li {
  position: relative;
  padding: 0 0 22px 4px;
}
.activity-timeline li:last-child {
  padding-bottom: 0;
}
.activity-timeline li::before {
  content: '';
  position: absolute;
  left: -23px;
  top: 6px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--primary);
  border: 2px solid var(--surface);
}
.activity-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.activity-meta time {
  margin: 0;
}
.activity-timeline .description {
  margin: 8px 0 0;
  line-height: 1.8;
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
@media (max-width: 760px) {
  .ticket-columns {
    grid-template-columns: 1fr;
  }
  .ticket-title {
    flex-wrap: wrap;
  }
  .ticket-title h2 {
    font-size: 16px;
  }
  .ticket-heading-actions {
    flex-wrap: wrap;
    justify-content: flex-end;
  }
  .ticket-description,
  .ticket-history,
  .ticket-properties {
    padding: 16px;
  }
}
</style>
