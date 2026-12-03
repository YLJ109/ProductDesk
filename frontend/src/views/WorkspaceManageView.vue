<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listWorkspaces, listInvitations, revokeInvitation, resendInvitation } from '../api/workspaces'
import type { ManagedInvitation } from '../api/workspaces'
import AppSelect from '../components/common/AppSelect.vue'
import AppIcon from '../components/common/AppIcon.vue'
import AppDialog from '../components/common/AppDialog.vue'
import type { Workspace } from '../types/workspace'
import WorkspaceMembersPanel from '../components/workspaces/WorkspaceMembersPanel.vue'
import InviteMemberDialog from '../components/workspaces/InviteMemberDialog.vue'
import TablePagination from '../components/common/TablePagination.vue'
import { requestError } from '../utils/requestError'
const keyword = ref('')
const memberRole = ref('')

const route = useRoute()
const router = useRouter()
const spaces = ref<Workspace[]>([])
const error = ref('')
const selected = computed(() => spaces.value.find((item) => item.id === route.params.workspaceId))
const tab = computed(() => String(route.params.tab || 'members'))
const busy = ref(false)
const detailsLoading = ref(false)
const spacesLoading = ref(true)
let disposed = false
let detailsRequest = 0
let spacesRequest = 0
const invitations = ref<ManagedInvitation[]>([])
const invitePage = ref(1)
const inviteTotal = ref(0)
const inviteOpen = ref(false)
const memberPanel = ref<InstanceType<typeof WorkspaceMembersPanel> | null>(null)
const tabs = [
  { value: 'members', label: '成员管理' },
  { value: 'invitations', label: '邀请成员' },
  { value: 'usage', label: '模型用量' },
]
function selectSpace(value: string): void {
  void router.push({ name: 'workspace-manage', params: { workspaceId: value, tab: tab.value } })
}
function selectTab(value: string): void {
  if (value === 'usage') {
    void router.push({ name: 'workspace-usage', params: { workspaceId: selected.value?.id } })
    return
  }
  void router.push({ name: 'workspace-manage', params: { workspaceId: selected.value?.id, tab: value } })
}
// 邀请窗口关闭后刷新服务端状态。
function closeInvitation(): void {
  inviteOpen.value = false
  void loadDetails()
}
function searchInvitations(): void {
  invitePage.value = 1
  void loadDetails()
}
function refresh(): void {
  if (tab.value === 'members') void memberPanel.value?.refresh()
  else void loadDetails()
}
const pending = ref<{ title: string; message: string; execute: () => Promise<unknown> } | null>(null)
const feedback = ref('')
const canManage = computed(() => ['owner', 'admin'].includes(selected.value?.current_role || ''))
function invitationStatus(item: ManagedInvitation): string {
  return item.accepted_at
    ? '已接受'
    : item.revoked_at
      ? '已撤销'
      : new Date(item.expires_at).getTime() <= Date.now()
        ? '已过期'
        : '待接受'
}
async function loadDetails(): Promise<void> {
  const request = ++detailsRequest
  const current = () => !disposed && request === detailsRequest
  invitations.value = []
  detailsLoading.value = false
  error.value = ''
  const id = selected.value?.id
  if (!id || !canManage.value) return
  detailsLoading.value = tab.value === 'invitations'
  try {
    if (tab.value === 'invitations') {
      const result = await listInvitations(id, invitePage.value, keyword.value.trim())
      if (current() && id === selected.value?.id && tab.value === 'invitations') {
        invitations.value = result.items
        inviteTotal.value = result.total
      }
    }
  } catch (cause) {
    if (current()) error.value = requestError(cause, '管理数据加载失败')
  } finally {
    if (current()) detailsLoading.value = false
  }
}
async function executePending(): Promise<void> {
  if (!pending.value || busy.value) return
  busy.value = true
  error.value = ''
  feedback.value = ''
  try {
    await pending.value.execute()
    pending.value = null
    window.dispatchEvent(new Event('management-changed'))
    feedback.value = '操作已完成'
    await load()
  } catch (cause) {
    error.value = requestError(cause, '操作失败，请刷新后重试')
  } finally {
    busy.value = false
  }
}
async function load(): Promise<void> {
  const request = ++spacesRequest
  spacesLoading.value = true
  error.value = ''
  try {
    const result = await listWorkspaces()
    if (disposed || request !== spacesRequest) return
    spaces.value = result
    if (!selected.value && spaces.value[0])
      await router.replace({ name: 'workspace-manage', params: { workspaceId: spaces.value[0].id, tab: tab.value } })
    await loadDetails()
  } catch (cause) {
    if (!disposed && request === spacesRequest) error.value = requestError(cause, '空间加载失败')
  } finally {
    if (!disposed && request === spacesRequest) spacesLoading.value = false
  }
}
onMounted(async () => {
  if (!['members', 'invitations'].includes(tab.value)) {
    await router.replace({ name: 'workspace-products', params: { workspaceId: route.params.workspaceId } })
    return
  }
  await load()
})
watch([() => route.params.workspaceId, () => route.params.tab], () => {
  keyword.value = ''
  memberRole.value = ''
  invitePage.value = 1
  inviteTotal.value = 0
  feedback.value = ''
  void loadDetails()
})
onBeforeUnmount(() => {
  disposed = true
  detailsRequest++
  spacesRequest++
})
</script>
<template>
  <section class="management-page">
    <h1 class="sr-only">{{ tabs.find((item) => item.value === tab)?.label }}</h1>
    <div class="admin-toolbar">
      <div class="space-control">
        <AppSelect
          :model-value="selected?.id || ''"
          :options="spaces.map((space) => ({ value: space.id, label: space.name }))"
          aria-label="管理工作空间"
          :disabled="busy"
          @change="selectSpace"
        />
      </div>
      <div class="mobile-section">
        <AppSelect :model-value="tab" :options="tabs" aria-label="管理页面" :disabled="busy" @change="selectTab" />
      </div>
      <TableSearch
        v-if="canManage"
        v-model="keyword"
        :label="tab === 'members' ? '搜索成员邮箱' : '搜索邀请邮箱'"
        :disabled="detailsLoading || busy"
        @search="tab === 'invitations' && searchInvitations()"
      />
      <AppSelect
        v-if="tab === 'members' && canManage"
        v-model="memberRole"
        :options="[
          { value: '', label: '全部角色' },
          { value: 'owner', label: '所有者' },
          { value: 'admin', label: '管理员' },
          { value: 'member', label: '普通成员' },
        ]"
        aria-label="成员角色"
        :disabled="busy"
      />
      <div class="toolbar-actions">
        <button class="icon-button" aria-label="刷新管理数据" :disabled="busy" @click="refresh">
          <AppIcon name="refresh" /></button
        ><button v-if="tab === 'invitations' && canManage" class="primary" :disabled="busy" @click="inviteOpen = true">
          <AppIcon name="plus" />邀请成员
        </button>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }} <button @click="load">重试</button></p>
    <p v-if="feedback" role="status">{{ feedback }}</p>
    <template v-if="selected">
      <WorkspaceMembersPanel
        v-if="tab === 'members'"
        :key="selected.id"
        ref="memberPanel"
        class="management-content"
        :workspace-id="selected.id"
        :owner-id="selected.owner_id"
        :keyword="keyword"
        :role="memberRole"
        @busy-change="busy = $event"
      />
      <section v-else-if="tab === 'invitations' && canManage" class="panel data-panel">
        <p v-if="detailsLoading" class="state" role="status">正在读取邀请…</p>
        <div v-else class="table-scroll" tabindex="0" aria-label="邀请列表，可滚动">
          <table>
            <thead>
              <tr>
                <th>邮箱</th>
                <th>角色</th>
                <th>状态</th>
                <th class="table-actions-heading">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in invitations" :key="item.id">
                <td data-label="邮箱">
                  <div class="table-identity">
                    <span class="table-identity-icon"><AppIcon name="mail" /></span>
                    <div class="table-identity-content">
                      {{ item.email
                      }}<span v-if="item.email.endsWith('@example.com') && item.email.startsWith('demo-')" class="badge"
                        >演示 · 未发邮件</span
                      >
                    </div>
                  </div>
                </td>
                <td data-label="角色">{{ item.role === 'admin' ? '管理员' : '成员' }}</td>
                <td data-label="状态">{{ invitationStatus(item) }}</td>
                <td
                  v-if="!item.accepted_at && (item.role !== 'admin' || selected.current_role === 'owner')"
                  data-label="操作"
                >
                  <button
                    class="danger"
                    v-if="!item.revoked_at"
                    :disabled="busy"
                    @click="
                      pending = {
                        title: '撤销邀请',
                        message: `撤销 ${item.email} 的邀请？原链接将失效。`,
                        execute: () => revokeInvitation(selected!.id, item.id),
                      }
                    "
                  >
                    <AppIcon name="close" />撤销
                  </button>
                  <button
                    class="edit-button"
                    :disabled="busy"
                    @click="
                      pending = {
                        title: '重新邀请',
                        message: `向 ${item.email} 发送新邀请？旧链接将失效。`,
                        execute: () => resendInvitation(selected!.id, item.id),
                      }
                    "
                  >
                    <AppIcon name="mail" />重新邀请
                  </button>
                </td>
                <td v-else data-label="操作">—</td>
              </tr>
              <tr v-if="!invitations.length">
                <td colspan="4" class="table-empty">{{ error ? '邀请读取失败，请重试。' : '暂无邀请记录' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <TablePagination
          :page="invitePage"
          :total-pages="Math.max(1, Math.ceil(inviteTotal / 20))"
          :total="inviteTotal"
          :disabled="busy"
          @page-change="
            (value) => {
              invitePage = value
              loadDetails()
            }
          "
        />
      </section>
      <p v-else-if="tab === 'invitations' && !canManage" class="page-state">当前角色无法管理邀请，请联系空间管理员。</p>
    </template>
    <p v-else-if="spacesLoading" class="page-state" role="status">正在读取工作空间…</p>
    <p v-else-if="!error" class="page-state">暂无可用空间</p>
    <InviteMemberDialog
      v-if="inviteOpen && selected"
      :workspace-id="selected.id"
      :owner-id="selected.owner_id"
      :workspace-name="selected.name"
      @busy-change="busy = $event"
      @close="closeInvitation"
    />
    <AppDialog :open="!!pending" :title="pending?.title || ''" :busy="busy" @close="pending = null"
      ><p>{{ pending?.message }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <footer>
        <button :disabled="busy" @click="pending = null">取消</button
        ><button class="primary" :disabled="busy" @click="executePending">{{ busy ? '提交中…' : '确定' }}</button>
      </footer></AppDialog
    >
  </section>
</template>
<style scoped>
.mobile-section {
  display: none;
}
td button {
  margin-right: 8px;
  white-space: nowrap;
}
@media (max-width: 640px) {
  .mobile-section {
    display: block;
    width: 116px;
    flex-shrink: 0;
  }
  .admin-toolbar:has(.primary) {
    flex-wrap: wrap;
  }
}
</style>
