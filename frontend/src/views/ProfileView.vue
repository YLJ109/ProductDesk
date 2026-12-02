<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { getCurrentUser, logout, updateAvatar, removeAvatar } from '../api/auth'
import { listWorkspaces } from '../api/workspaces'
import type { Workspace } from '../types/workspace'
import AppSelect from '../components/common/AppSelect.vue'
import { requestError } from '../utils/requestError'
import AppIcon from '../components/common/AppIcon.vue'
import UserAvatar from '../components/common/UserAvatar.vue'

const router = useRouter()
const email = ref('')
const avatarBusy = ref(false),
  hasAvatar = ref(false)
const avatarInput = ref<HTMLInputElement>()
const avatarNotice = ref('')
async function saveAvatar(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || avatarBusy.value) return
  if (file.size > 2 * 1024 * 1024) {
    error.value = '图片不能超过 2 MB'
    input.value = ''
    return
  }
  await changeAvatar(file)
  input.value = ''
}
async function changeAvatar(file?: File): Promise<void> {
  if (avatarBusy.value) return
  avatarBusy.value = true
  error.value = ''
  avatarNotice.value = ''
  try {
    const user = file ? await updateAvatar(file) : await removeAvatar()
    hasAvatar.value = !!user.avatar_url
    avatarNotice.value = file ? '头像已保存' : '已恢复默认头像'
    window.dispatchEvent(new Event('avatar-changed'))
  } catch (cause) {
    error.value = requestError(cause, '头像保存失败')
  } finally {
    avatarBusy.value = false
  }
}
const spaces = ref<Workspace[]>([])
const workspaceId = ref('')
const canManage = computed(() =>
  ['owner', 'admin'].includes(spaces.value.find((space) => space.id === workspaceId.value)?.current_role || ''),
)
const roleLabels: Record<string, string> = { owner: '空间所有者', admin: '管理员', member: '成员' }
const roleLabel = computed(
  () => roleLabels[spaces.value.find((space) => space.id === workspaceId.value)?.current_role || ''] || '成员',
)
const error = ref('')
const busy = ref(false)
let disposed = false
async function load(): Promise<void> {
  error.value = ''
  try {
    const [user, items] = await Promise.all([getCurrentUser(), listWorkspaces()])
    if (!disposed) {
      email.value = user.email
      hasAvatar.value = !!user.avatar_url
      spaces.value = items
      workspaceId.value = items[0]?.id || ''
    }
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '账号加载失败')
  }
}
async function signOut(): Promise<void> {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    try {
      await logout()
    } catch (cause) {
      if (!isAxiosError(cause) || cause.response?.status !== 401) throw cause
    }
    await router.replace({ name: 'login' })
  } catch (cause) {
    error.value = requestError(cause, '退出失败，请重试')
  } finally {
    busy.value = false
  }
}
onMounted(load)
onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <section class="profile-page">
    <div class="profile-grid">
      <div class="profile-main">
        <section class="profile-card">
          <div class="identity">
            <UserAvatar class="profile-avatar" />
            <div>
              <h2>{{ email.split('@')[0] || '当前账号' }}</h2>
              <p>{{ email || '正在加载…' }}</p>
            </div>
          </div>
          <div class="avatar-actions">
            <input
              ref="avatarInput"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              hidden
              aria-label="选择头像图片"
              @change="saveAvatar"
            /><button :disabled="avatarBusy" @click="avatarInput?.click()">
              <AppIcon name="edit" />{{ avatarBusy ? '正在保存…' : '更换头像' }}</button
            ><button v-if="hasAvatar" class="quiet-button" :disabled="avatarBusy" @click="changeAvatar()">
              <AppIcon name="trash" />移除头像</button
            ><small>JPG、PNG、WebP，最大 2 MB</small>
          </div>
          <p v-if="avatarNotice" role="status">{{ avatarNotice }}</p>
          <h2 class="account-section-title"><AppIcon name="shield" />账号与安全</h2>
          <dl class="account-fields">
            <div>
              <dt>登录邮箱</dt>
              <dd>{{ email || '—' }}</dd>
            </div>
            <div>
              <dt>密码</dt>
              <dd>
                <RouterLink :to="{ name: 'password-reset' }">重置密码 <AppIcon name="arrow" /></RouterLink>
              </dd>
            </div>
          </dl>
        </section>
        <section class="profile-card session-card">
          <div>
            <h2><AppIcon name="logout" />登录会话</h2>
          </div>
          <button class="danger" :disabled="busy" @click="signOut">
            <AppIcon name="logout" />{{ busy ? '正在退出…' : '退出登录' }}
          </button>
        </section>
      </div>
      <aside class="profile-card workspace-card">
        <header>
          <AppIcon name="box" />
          <h2>我的工作空间</h2>
          <span>{{ spaces.length }}</span>
        </header>
        <template v-if="spaces.length">
          <AppSelect
            v-model="workspaceId"
            :options="spaces.map((space) => ({ value: space.id, label: space.name }))"
            aria-label="服务工作空间"
            icon="grid"
          />
          <div class="membership">
            <span>当前角色</span><strong>{{ roleLabel }}</strong>
          </div>
          <nav aria-label="空间服务">
            <RouterLink class="service-link" :to="{ name: 'workspace-tickets', params: { workspaceId } }"
              ><AppIcon name="clipboard" />售后工单<AppIcon class="service-arrow" name="arrow"
            /></RouterLink>
            <RouterLink
              v-if="canManage"
              class="service-link"
              :to="{ name: 'workspace-manage', params: { workspaceId, tab: 'members' } }"
              ><AppIcon name="user" />成员管理<AppIcon class="service-arrow" name="arrow"
            /></RouterLink>
            <RouterLink
              v-if="canManage"
              class="service-link"
              :to="{ name: 'workspace-manage', params: { workspaceId, tab: 'invitations' } }"
              ><AppIcon name="mail" />邀请成员<AppIcon class="service-arrow" name="arrow"
            /></RouterLink>
          </nav>
        </template>
        <p v-else class="empty-workspace">暂无已加入的空间</p>
      </aside>
    </div>
    <p v-if="error" role="alert">{{ error }} <button v-if="!email" @click="load">重试</button></p>
  </section>
</template>
<style scoped>
.profile-avatar {
  width: 58px;
  height: 58px;
}
.avatar-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 var(--section-gap);
  padding: var(--section-gap) 0;
  border-bottom: 1px solid var(--border);
}
.avatar-actions small {
  color: var(--muted);
}
.profile-page {
  width: 100%;
}
.profile-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: var(--section-gap);
  align-items: start;
}
.profile-main {
  display: grid;
  gap: var(--section-gap);
}
.profile-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  background: var(--surface);
  padding: var(--panel-padding);
}
.profile-card h2 {
  font-size: 14px;
  margin: 0;
  font-weight: 600;
}
.profile-card p {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.identity {
  display: flex;
  align-items: center;
  gap: 16px;
}
.identity h2 {
  font-size: 17px;
}
.account-fields {
  margin: 0;
}
.account-fields > div {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  padding: 16px 0;
  border-bottom: 1px solid var(--border);
  font-size: 13px;
}
.account-fields > div:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}
.account-fields dt {
  color: var(--muted);
}
.account-fields dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.account-fields a {
  display: inline-flex;
  gap: 12px;
}
.session-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.session-card > button {
  flex-shrink: 0;
}
.workspace-card header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 20px;
}
.workspace-card header svg {
  width: 18px;
  height: 18px;
  color: var(--muted);
}
.workspace-card header > span {
  margin-left: auto;
  color: var(--muted);
  font-size: 12px;
}
.membership {
  display: flex;
  justify-content: space-between;
  margin: 16px 0;
  font-size: 12px;
  color: var(--muted);
}
.membership strong {
  font-weight: 500;
  color: var(--text);
}
.workspace-card nav {
  border-top: 1px solid var(--border);
  padding-top: 8px;
}
.service-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 8px;
  border-radius: var(--radius-control);
  font-size: 13px;
  color: var(--text);
}
.service-link svg {
  width: 16px;
  height: 16px;
  color: var(--muted);
}
.service-link .service-arrow {
  margin-left: auto;
  color: var(--muted);
}
[role='alert'] {
  color: var(--danger);
}
.identity > div {
  min-width: 0;
}
.identity h2 {
  overflow-wrap: anywhere;
}
.account-section-title,
.session-card h2 {
  display: flex;
  align-items: center;
  gap: 8px;
}
.account-section-title svg,
.session-card h2 svg,
.account-fields a svg {
  width: 16px;
  height: 16px;
  color: var(--muted);
}
.session-card {
  border: 0;
  border-top: 1px solid var(--border);
  border-radius: 0;
  padding: 24px 0;
}
.workspace-card {
}
.service-link:hover {
  background: var(--surface);
  color: var(--primary);
}
@media (max-width: 900px) {
  .profile-grid {
    grid-template-columns: 1fr;
    gap: var(--section-gap);
  }
  .profile-page {
  }
  .profile-card {
    padding: var(--panel-padding);
  }
}
</style>
