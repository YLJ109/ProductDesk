<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { logout } from '../../api/auth'
import UserMenu from '../common/UserMenu.vue'
import AppDialog from '../common/AppDialog.vue'

defineProps<{ busy: boolean }>()
const emit = defineEmits<{ loggingOut: [value: boolean] }>()
const router = useRouter()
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
    <div class="brand-logo"><img src="/brand-logo.png" alt="" width="38" height="38" /><span>产品工作台</span></div>
    <UserMenu :busy="busy" :logging-out="loggingOut" @logout="!busy && handleLogout()" />
    <AppDialog :open="!!error" title="退出登录" @close="error = ''">
      <p role="alert">{{ error }}</p>
    </AppDialog>
  </header>
</template>

<style scoped>
.topbar {
  flex-shrink: 0;
  height: 72px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 28px;
  background: white;
  border-bottom: 1px solid #e5eaf2;
}
.brand-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.5px;
  white-space: nowrap;
}
.brand-logo img {
  object-fit: contain;
}
@media (max-width: 640px) {
  .topbar {
    flex-shrink: 0;
    height: 64px;
    padding: 0 16px;
  }
  .brand-logo {
    font-size: 17px;
    gap: 6px;
  }
  .brand-logo img {
    width: 30px;
    height: 30px;
  }
}
</style>
