<script setup lang="ts">
import { isUnauthorizedRecovery } from '../api/http'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, RouterLink, useRoute, useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import AuthLayout from '../components/auth/AuthLayout.vue'
import AppIcon from '../components/common/AppIcon.vue'
import { getCurrentUser, logout } from '../api/auth'
import { acceptInvitation } from '../api/invitations'
import { requestError } from '../utils/requestError'

const route = useRoute()
const router = useRouter()
const token = computed(() => (typeof route.params.token === 'string' ? route.params.token : ''))
const valid = computed(() => /^[A-Za-z0-9_-]{43}$/.test(token.value))
const email = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const outcome = ref<'ready' | 'success' | 'invalid' | 'member'>('ready')
const workspaceId = ref('')
let sequence = 0
let disposed = false
let allowNavigation = false
onBeforeUnmount(() => {
  disposed = true
  sequence += 1
})
onBeforeRouteLeave(() => {
  if (isUnauthorizedRecovery()) return true
  if (busy.value && !allowNavigation) return false
})
onBeforeRouteUpdate(() => {
  if (busy.value) return false
})

async function loadIdentity(): Promise<void> {
  const current = ++sequence
  loading.value = true
  email.value = ''
  error.value = ''
  outcome.value = valid.value ? 'ready' : 'invalid'
  workspaceId.value = ''
  try {
    if (!valid.value) return
    const user = await getCurrentUser()
    if (!disposed && current === sequence) email.value = user.email
  } catch (cause: unknown) {
    if (!disposed && current === sequence) error.value = requestError(cause, '无法读取当前账号，请重试。')
  } finally {
    if (!disposed && current === sequence) loading.value = false
  }
}
watch(token, loadIdentity, { immediate: true })

async function accept(): Promise<void> {
  if (busy.value || loading.value || !email.value || !valid.value || outcome.value !== 'ready') return
  busy.value = true
  error.value = ''
  try {
    const result = await acceptInvitation(token.value)
    if (disposed) return
    workspaceId.value = result.workspace_id
    outcome.value = 'success'
  } catch (cause: unknown) {
    if (disposed) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (status === 400) outcome.value = 'invalid'
    else if (status === 409) outcome.value = 'member'
    else if (status === 401) {
      allowNavigation = true
      await router.replace({ name: 'login', query: { redirect: route.path } })
    } else error.value = requestError(cause, '未能确认加入结果，请先查看我的空间，再决定是否重试。')
  } finally {
    busy.value = false
    allowNavigation = false
  }
}

async function switchAccount(): Promise<void> {
  if (busy.value || loading.value) return
  busy.value = true
  error.value = ''
  try {
    try {
      await logout()
    } catch (cause: unknown) {
      if (!isAxiosError(cause) || cause.response?.status !== 401) throw cause
    }
    allowNavigation = true
    await router.replace({ name: 'login', query: { redirect: route.path } })
  } catch {
    error.value = '切换账号失败，请重试。'
  } finally {
    busy.value = false
    allowNavigation = false
  }
}
</script>

<template>
  <AuthLayout :title="outcome === 'success' ? '已加入工作空间' : '工作空间邀请'">
    <div class="invitation-body" :aria-busy="busy || loading">
      <template v-if="outcome === 'success'">
        <p role="status">邀请已接受，可以进入工作空间。</p>
        <RouterLink class="primary-action" :to="{ name: 'workspace-products', params: { workspaceId } }"
          >进入工作空间<AppIcon name="arrow"
        /></RouterLink>
      </template>
      <template v-else-if="outcome === 'invalid'">
        <p role="alert">邀请已失效，请联系管理员重新邀请。</p>
      </template>
      <template v-else-if="outcome === 'member'">
        <p role="status">你已经是空间成员，可以从我的空间进入。</p>
      </template>
      <template v-else>
        <div class="account">
          <AppIcon name="user" /><span>{{ loading ? '正在读取账号…' : email || '账号信息暂不可用' }}</span>
        </div>
        <p v-if="error" class="request-error" role="alert">{{ error }}</p>
        <button v-if="!email && !loading" type="button" @click="loadIdentity">重新加载账号</button>
        <button class="primary-action" type="button" :disabled="busy || loading || !email" @click="accept">
          {{ busy ? '正在处理…' : '接受邀请' }}<AppIcon name="arrow" />
        </button>
        <button class="switch-account" type="button" :disabled="busy || loading" @click="switchAccount">
          使用其他邮箱登录
        </button>
      </template>
    </div>
    <template #footer
      ><RouterLink v-if="!busy" class="back-link" :to="{ name: 'products' }">查看我的空间</RouterLink></template
    >
  </AuthLayout>
</template>

<style scoped>
.invitation-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
p {
  margin: 0;
  line-height: 1.7;
}
.account {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #475569;
  overflow-wrap: anywhere;
}
.account span {
  min-width: 0;
}
.primary-action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 14px 18px;
  border: 1px solid #2459c4;
  border-radius: 10px;
  background: #2459c4;
  color: white;
  font-weight: 600;
  text-decoration: none;
}
.switch-account {
  border: 0;
  background: transparent;
  color: #2459c4;
  align-self: center;
}
</style>
