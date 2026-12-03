<script setup lang="ts">
import { matchesKeyword } from '../../utils/listFilter'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getCurrentUser } from '../../api/auth'
import { listWorkspaceMembers, removeWorkspaceMember, updateWorkspaceMemberRole } from '../../api/workspaces'
import type { WorkspaceMember, WorkspaceRole } from '../../types/workspace'
import { requestError } from '../../utils/requestError'
import AppDialog from '../common/AppDialog.vue'
import AppIcon from '../common/AppIcon.vue'
import TablePagination from '../common/TablePagination.vue'

const props = withDefaults(defineProps<{ workspaceId: string; ownerId: string; keyword?: string; role?: string }>(), {
  keyword: '',
  role: '',
})
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
const members = ref<WorkspaceMember[]>([])
const userId = ref('')
const page = ref(1)
const filteredMembers = computed(() =>
  members.value.filter(
    (member) => matchesKeyword(props.keyword, member.email) && (!props.role || member.role === props.role),
  ),
)
watch([() => props.keyword, () => props.role], () => {
  page.value = 1
})
const pages = computed(() => Math.max(1, Math.ceil(filteredMembers.value.length / 10)))
const visibleMembers = computed(() => filteredMembers.value.slice((page.value - 1) * 10, page.value * 10))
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
      page.value = Math.min(page.value, pages.value)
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
defineExpose({ refresh: load })
onMounted(load)
onBeforeUnmount(() => {
  disposed = true
  emit('busyChange', false)
})
</script>

<template>
  <section class="members-section">
    <div class="members-panel" :aria-busy="loading || saving">
      <p v-if="error" class="feedback error" role="alert">
        {{ error }} <button :disabled="saving || loading" @click="load">重试</button>
      </p>
      <p v-if="message" class="feedback success" role="status">{{ message }}</p>
      <AppDialog
        :open="!!pending"
        :title="pending?.role ? '修改成员角色' : '移除成员'"
        :busy="saving"
        @close="pending = null"
        ><div v-if="pending" class="confirmation-content">
          <p class="confirmation">
            {{ pending.role ? `将角色修改为${labels[pending.role]}？` : '确认移除这位成员？' }}
          </p>
          <p class="email">{{ pending.member.email }}</p>
          <p v-if="!pending.role" class="muted">移除后，该成员将无法访问此空间。</p>
          <div class="actions">
            <button :disabled="saving" @click="pending = null">取消</button>
            <button :class="pending.role ? 'primary' : 'danger'" :disabled="saving" @click="confirm">
              {{ saving ? '正在保存…' : '确认' }}
            </button>
          </div>
        </div></AppDialog
      >
      <div class="panel data-panel">
        <div class="table-scroll" tabindex="0" aria-label="成员列表，可滚动">
          <table>
            <thead>
              <tr>
                <th scope="col">成员邮箱</th>
                <th scope="col">角色</th>
                <th scope="col" class="table-actions-heading">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="member in visibleMembers" :key="member.user_id">
                <td data-label="成员邮箱">
                  <div class="table-identity">
                    <span class="table-identity-icon"><AppIcon name="user" /></span>
                    <div class="table-identity-content">
                      {{ member.email
                      }}<span
                        v-if="member.email.endsWith('@example.com') && member.email.startsWith('demo-')"
                        class="badge"
                        >演示成员</span
                      ><span v-if="member.user_id === userId" class="muted"> · 我</span>
                    </div>
                  </div>
                </td>
                <td data-label="角色">
                  <span class="badge">{{ labels[member.role] }}</span>
                </td>
                <td data-label="操作">
                  <div class="row-actions">
                    <button
                      class="edit-button"
                      v-if="isOwner && !protectedMember(member)"
                      :disabled="saving"
                      @click="prepare(member, member.role === 'admin' ? 'member' : 'admin')"
                    >
                      <AppIcon name="shield" />{{ member.role === 'admin' ? '设为成员' : '设为管理员' }}
                    </button>
                    <button v-if="canRemove(member)" class="remove" :disabled="saving" @click="prepare(member)">
                      <AppIcon name="trash" />移除
                    </button>
                    <span v-if="!canRemove(member) && !(isOwner && !protectedMember(member))" class="muted">—</span>
                  </div>
                </td>
              </tr>
              <tr v-if="!filteredMembers.length">
                <td colspan="3" class="table-empty">{{ loading ? '正在加载…' : '暂无成员' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <TablePagination
          :page="page"
          :total-pages="pages"
          :total="filteredMembers.length"
          :disabled="loading || saving"
          @page-change="page = $event"
        />
      </div>
    </div>
  </section>
</template>

<style scoped>
.members-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 0;
}
p {
  margin: 0;
}
.list-tools,
.actions,
.row-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.list-tools {
  justify-content: space-between;
}
.actions {
  justify-content: flex-end;
}
.muted {
  color: var(--muted);
  font-size: 13px;
}
.confirmation-content {
  display: grid;
  gap: 16px;
  overflow-wrap: anywhere;
}
.confirmation {
  font-weight: 600;
}
</style>
