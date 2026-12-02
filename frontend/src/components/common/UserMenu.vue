<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useEventListener } from '@vueuse/core'
import { getCurrentUser } from '../../api/auth'
import type { CurrentUserResponse } from '../../types/auth'
import AppIcon from './AppIcon.vue'
import UserAvatar from './UserAvatar.vue'

defineProps<{ busy: boolean; loggingOut: boolean }>()
const emit = defineEmits<{ logout: [] }>()
const user = ref<CurrentUserResponse | null>(null)
const error = ref('')
const loading = ref(false)
const menu = ref<HTMLDetailsElement | null>(null)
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
function logout(): void {
  if (menu.value) menu.value.open = false
  emit('logout')
}
useEventListener(document, 'focusin', closeMenu)
useEventListener(document, 'pointerdown', closeMenu) // 卸载时自动移除监听
useEventListener(document, 'keydown', escapeMenu)
onMounted(() => void loadUser())
onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <details ref="menu" class="user-menu">
    <summary aria-label="用户菜单">
      <UserAvatar />
      <span class="user-name">{{ displayName }}</span>
      <AppIcon name="chevron" />
    </summary>
    <div class="dropdown">
      <p class="email" tabindex="0" @click.stop>{{ user?.email || error || '正在加载账户…' }}</p>
      <button class="logout" type="button" :disabled="busy || loggingOut" @click="logout">
        <AppIcon name="logout" />{{ loggingOut ? '正在退出…' : '退出登录' }}
      </button>
    </div>
  </details>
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
  padding: 3px 6px;
  border-radius: 6px;
  list-style: none;
}
summary::-webkit-details-marker {
  display: none;
}
summary:hover,
details[open] summary {
  background: #f1f5fa;
}
.avatar {
  width: 28px;
  height: 28px;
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
  font-size: 12px;
  font-weight: 600;
}
.dropdown {
  position: absolute;
  right: 0;
  top: calc(100% + 10px);
  width: 208px;
  max-width: calc(100vw - 32px);
  padding: 8px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  box-shadow: 0 12px 36px #17203318;
  z-index: 30;
}
.email {
  margin: 0 0 6px;
  padding: 10px;
  border-bottom: 1px solid #edf0f5;
  font-size: 13px;
  cursor: text;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.dropdown button {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  border: none;
  text-align: left;
  justify-content: flex-start;
}
.dropdown button:hover:not(:disabled) {
  background: #f1f5fa;
}
.dropdown .logout {
  color: #b42333;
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
