<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { getCurrentUser } from '../../api/auth'
import type { CurrentUserResponse } from '../../types/auth'
import AppIcon from './AppIcon.vue'

defineProps<{ busy: boolean; loggingOut: boolean }>()
const emit = defineEmits<{ logout: [] }>()
const user = ref<CurrentUserResponse | null>(null)
const error = ref('')
const loading = ref(false)
const menu = ref<HTMLDetailsElement | null>(null)
const profile = ref<HTMLDialogElement | null>(null)
const displayName = computed(() => user.value?.email.split('@')[0] || (loading.value ? '加载中' : '账户'))
let disposed = false

async function loadUser(): Promise<void> {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const result = await getCurrentUser()
    if (!disposed) user.value = result
  } catch {
    if (!disposed) error.value = '账户信息加载失败'
  } finally {
    if (!disposed) loading.value = false
  }
}

function closeMenu(event: Event): void {
  if (menu.value && !menu.value.contains(event.target as Node)) menu.value.open = false
}
function escapeMenu(event: KeyboardEvent): void {
  if (event.key === 'Escape' && menu.value?.open) {
    menu.value.open = false
    menu.value.querySelector('summary')?.focus()
  }
}
function showProfile(): void {
  if (menu.value) menu.value.open = false
  profile.value?.showModal()
}
function logout(): void {
  if (menu.value) menu.value.open = false
  emit('logout')
}
onMounted(() => {
  void loadUser()
  document.addEventListener('pointerdown', closeMenu)
  document.addEventListener('keydown', escapeMenu)
})
onBeforeUnmount(() => {
  disposed = true
  document.removeEventListener('pointerdown', closeMenu)
  document.removeEventListener('keydown', escapeMenu)
})
</script>

<template>
  <details
    ref="menu"
    class="user-menu"
    @focusout="
      (event: FocusEvent) => {
        if (menu && !menu.contains(event.relatedTarget as Node)) menu.open = false
      }
    "
  >
    <summary aria-label="用户菜单">
      <span class="avatar"><AppIcon name="user" /></span>
      <span class="user-name">{{ displayName }}</span>
      <AppIcon name="chevron" />
    </summary>
    <div class="dropdown">
      <p class="email">{{ user?.email || error || '正在加载账户…' }}</p>
      <button type="button" @click="showProfile"><AppIcon name="user" />个人信息</button>
      <button class="logout" type="button" :disabled="busy || loggingOut" @click="logout">
        <AppIcon name="logout" />{{ loggingOut ? '正在退出…' : '退出登录' }}
      </button>
    </div>
  </details>
  <dialog
    ref="profile"
    class="profile"
    aria-labelledby="profile-title"
    @click="
      (event: MouseEvent) => {
        if (event.target === profile) profile?.close()
      }
    "
  >
    <header>
      <h2 id="profile-title">个人信息</h2>
      <button type="button" aria-label="关闭个人信息" @click="profile?.close()"><AppIcon name="close" /></button>
    </header>
    <dl v-if="user">
      <dt>邮箱</dt>
      <dd>{{ user.email }}</dd>
      <dt>用户编号</dt>
      <dd>{{ user.id }}</dd>
    </dl>
    <div v-else>
      <p role="status">{{ error || '正在加载账户…' }}</p>
      <button v-if="error" type="button" :disabled="loading" @click="loadUser">重新加载</button>
    </div>
  </dialog>
</template>

<style scoped>
.user-menu {
  position: relative;
}
summary {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  padding: 6px 8px;
  border-radius: 10px;
  list-style: none;
}
summary::-webkit-details-marker {
  display: none;
}
summary:hover,
details[open] summary {
  background: #f1f5fa;
}
summary:focus-visible {
  outline: 3px solid #93c5fd;
}
.avatar {
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #eaf0ff;
  color: #2459c4;
}
.user-name {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 600;
}
.dropdown {
  position: absolute;
  right: 0;
  top: calc(100% + 10px);
  width: 264px;
  max-width: calc(100vw - 32px);
  padding: 8px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 12px 36px #17203318;
  z-index: 30;
}
.email {
  margin: 0 0 6px;
  padding: 10px;
  border-bottom: 1px solid #edf0f5;
  color: #64748b;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.dropdown button {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  border: none;
  text-align: left;
}
.dropdown button:hover:not(:disabled) {
  background: #f1f5fa;
}
.dropdown .logout {
  color: #b42333;
}
.profile {
  width: min(440px, calc(100vw - 32px));
  padding: 24px;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  color: #172033;
}
.profile::backdrop {
  background: #17203366;
}
.profile header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}
.profile h2 {
  margin: 0;
  font-size: 20px;
}
.profile header button {
  display: flex;
  padding: 6px;
  border: none;
}
dl {
  display: grid;
  gap: 10px;
  margin: 24px 0 0;
}
dt {
  color: #64748b;
  font-size: 13px;
}
dd {
  margin: 0 0 12px;
  overflow-wrap: anywhere;
}
@media (max-width: 480px) {
  .user-name {
    max-width: 100px;
  }
}
</style>
