<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getCurrentUser } from '../../api/auth'
import { listWorkspaceMembers, removeWorkspaceMember, updateWorkspaceMemberRole } from '../../api/workspaces'
import type { WorkspaceMember, WorkspaceRole } from '../../types/workspace'
import { requestError } from '../../utils/requestError'
import AppDialog from '../common/AppDialog.vue'
import AppIcon from '../common/AppIcon.vue'

const props = defineProps<{ workspaceId: string; ownerId: string }>()
const emit = defineEmits<{ close: []; busyChange: [busy: boolean] }>()
const members = ref<WorkspaceMember[]>([])
const userId = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const message = ref('')
const pending = ref<{ member: WorkspaceMember; role?: 'admin' | 'member' } | null>(null)
const labels: Record<WorkspaceRole, string> = { owner: '所有者', admin: '管理员', member: '普通成员' }
const operator = computed(() => members.value.find((member) => member.user_id === userId.value))
const isOwner = computed(() => operator.value?.role === 'owner' && userId.value === props.ownerId)
let disposed = false

function protectedMember(member: WorkspaceMember): boolean {
  return member.role === 'owner' || member.user_id === props.ownerId
}
function canRemove(member: WorkspaceMember): boolean {
  return !protectedMember(member) && (isOwner.value || (operator.value?.role === 'admin' && member.role === 'member'))
}
async function load(): Promise<void> {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  members.value = []
  try {
    const [user, rows] = await Promise.all([getCurrentUser(), listWorkspaceMembers(props.workspaceId)])
    if (!disposed) {
      userId.value = user.id
      members.value = rows
    }
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '成员列表加载失败，请重试。')
  } finally {
    if (!disposed) loading.value = false
  }
}
function prepare(member: WorkspaceMember, role?: 'admin' | 'member'): void {
  if (saving.value || loading.value) return
  error.value = ''
  message.value = ''
  pending.value = { member, role }
}
async function confirm(): Promise<void> {
  const action = pending.value
  if (!action || saving.value) return
  saving.value = true
  emit('busyChange', true)
  error.value = ''
  try {
    if (action.role) await updateWorkspaceMemberRole(props.workspaceId, action.member.user_id, { role: action.role })
    else await removeWorkspaceMember(props.workspaceId, action.member.user_id)
    if (!disposed) message.value = action.role ? '成员角色已更新。' : '成员已移除。'
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '操作结果未能确认，请刷新成员列表后再操作。')
  } finally {
    if (!disposed) {
      pending.value = null
      // 无论成功失败都重新取权限，避免继续使用过期的成员角色。
      try {
        members.value = await listWorkspaceMembers(props.workspaceId)
      } catch (cause) {
        members.value = []
        error.value = requestError(cause, '无法刷新成员列表，请重试。')
      }
      saving.value = false
      emit('busyChange', false)
    }
  }
}
onMounted(load)
onBeforeUnmount(() => {
  disposed = true
  emit('busyChange', false)
})
</script>

<template>
  <AppDialog :open="true" title="成员管理" :busy="saving" @close="emit('close')">
    <div class="members-panel" :aria-busy="loading || saving">
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="message" class="success" role="status">{{ message }}</p>
      <template v-if="pending">
        <p class="confirmation">{{ pending.role ? `将角色修改为${labels[pending.role]}？` : '确认移除这位成员？' }}</p>
        <p class="email">{{ pending.member.email }}</p>
        <p v-if="!pending.role" class="muted">移除后，该成员将无法访问此空间。</p>
        <div class="actions">
          <button :disabled="saving" @click="pending = null">取消</button>
          <button :class="pending.role ? 'primary' : 'danger'" :disabled="saving" @click="confirm">
            {{ saving ? '正在保存…' : '确认' }}
          </button>
        </div>
      </template>
      <template v-else>
        <div class="list-tools">
          <span class="muted">{{ loading ? '正在加载…' : `${members.length} 位成员` }}</span><button
            :disabled="loading || saving"
            @click="load"
          >
            <AppIcon name="refresh" />刷新
          </button>
        </div>
        <ul v-if="members.length" class="member-list">
          <li v-for="member in members" :key="member.user_id">
            <div class="identity">
              <AppIcon name="user" />
              <div>
                <p class="email">{{ member.email }}</p>
                <span class="muted">{{ labels[member.role] }}{{ member.user_id === userId ? ' · 我' : '' }}</span>
              </div>
            </div>
            <div class="actions">
              <button
                v-if="isOwner && !protectedMember(member)"
                :disabled="saving"
                @click="prepare(member, member.role === 'admin' ? 'member' : 'admin')"
              >
                {{ member.role === 'admin' ? '设为成员' : '设为管理员' }}
              </button>
              <button v-if="canRemove(member)" class="remove" :disabled="saving" @click="prepare(member)">移除</button>
            </div>
          </li>
        </ul>
        <p v-else-if="!loading && !error" class="muted">暂无成员</p>
      </template>
    </div>
  </AppDialog>
</template>

<style scoped>
.members-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
p {
  margin: 0;
}
.list-tools,
.identity,
.actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.list-tools {
  justify-content: space-between;
}
.member-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 16px 0;
  border-bottom: 1px solid #edf0f5;
}
li:last-child {
  border-bottom: 0;
}
.identity {
  min-width: 0;
}
.identity > div {
  min-width: 0;
  display: grid;
  gap: 6px;
}
.email {
  overflow-wrap: anywhere;
}
.muted {
  color: #64748b;
  font-size: 14px;
}
.actions {
  justify-content: flex-end;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.error,
.remove {
  color: #b91c1c;
}
.error,
.success {
  padding: 12px;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.error {
  background: #fff1f2;
}
.success {
  color: #047857;
  background: #ecfdf5;
}
.primary {
  background: #2459c4;
  color: white;
  border-color: #2459c4;
}
.danger {
  background: #b91c1c;
  color: white;
  border-color: #b91c1c;
}
.confirmation {
  font-size: 18px;
  font-weight: 600;
}
@media (max-width: 600px) {
  li {
    align-items: stretch;
    flex-direction: column;
    gap: 12px;
  }
}
</style>
