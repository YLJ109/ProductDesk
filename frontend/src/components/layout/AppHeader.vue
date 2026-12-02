<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { logout } from '../../api/auth'
import UserMenu from '../common/UserMenu.vue'
import AppDialog from '../common/AppDialog.vue'

defineProps<{ busy: boolean }>()
const emit = defineEmits<{ loggingOut: [value: boolean] }>()
const router = useRouter()
const route = useRoute()
const section = computed(() => {
  const name = String(route.name)
  if (name.includes('chat')) return '智能助手'
  if (name.includes('ticket')) return '售后工单'
  if (name === 'workspace-manage') return route.params.tab === 'members' ? '成员管理' : '邀请成员'
  if (name === 'workspace-usage') return '模型用量'
  if (name === 'profile') return '个人信息'
  if (name.includes('knowledge')) return '知识库'
  if (name.startsWith('platform-')) return String(route.meta.title ?? '平台管理')
  return '产品资料'
})
const loggingOut = ref(false)
const error = ref('')
async function handleLogout(): Promise<void> {
  if (loggingOut.value) return
  loggingOut.value = true
  emit('loggingOut', true)
  try {
    try {
      await logout()
    } catch (cause: unknown) {
      if (!isAxiosError(cause) || cause.response?.status !== 401) throw cause
    }
    await router.replace({ name: 'login' })
  } catch {
    error.value = '退出失败，请重试；如果已经退出，请刷新页面。'
  } finally {
    loggingOut.value = false
    emit('loggingOut', false)
  }
}
</script>

<template>
  <header class="topbar">
    <div class="brand-logo">
      <span class="brand-description">{{ section }}</span>
    </div>
    <div class="header-account">
      <UserMenu :busy="busy" :logging-out="loggingOut" @logout="!busy && handleLogout()" />
    </div>
    <AppDialog :open="!!error" title="退出登录" @close="error = ''">
      <p role="alert">{{ error }}</p>
    </AppDialog>
  </header>
</template>

<style scoped>
.topbar {
  height: 54px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 0 20px;
  border-bottom: 1px solid var(--border);
  background: white;
}
.brand-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
  font-size: 17px;
  font-weight: 650;
  letter-spacing: -0.4px;
}
.brand-description {
  color: #687180;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0;
}
.header-account {
  margin-left: auto;
}
@media (max-width: 640px) {
  .topbar {
    height: 48px;
    padding: 0 16px;
  }
  .header-account {
    display: none;
  }
}
</style>
