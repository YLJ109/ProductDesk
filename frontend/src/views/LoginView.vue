<script setup lang="ts">
import { invitationReturnPath } from '../utils/loginRedirect'
import AuthLayout from '../components/auth/AuthLayout.vue'
import CodeLoginForm from '../components/auth/CodeLoginForm.vue'
import PasswordLoginForm from '../components/auth/PasswordLoginForm.vue'
import PasswordSetupForm from '../components/auth/PasswordSetupForm.vue'
import { useCountdown } from '../composables/useCountdown'
import { requestError, retryAfterSeconds } from '../utils/requestError'
import AuthIcon from '../components/common/AppIcon.vue'

import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { isAxiosError } from 'axios'

import { loginByCode, loginByPassword, requestLoginCode, setupPassword } from '../api/auth'
import SliderVerification from '../components/auth/SliderVerification.vue'
import { passwordError } from '../utils/password'
import type { HumanVerifyResponse } from '../types/humanVerification'

const route = useRoute()

const email = ref('')

const sending = ref(false)

const errorMessage = ref('')
const successMessage = ref(route.query.passwordReset === 'success' ? '密码已重置，请使用新密码登录。' : '')

const router = useRouter()
const code = ref('')
const submitting = ref(false)

const setupTicket = ref('') // 首次设置密码凭证，仅保存在内存
const password = ref('')
const confirmPassword = ref('')

const loginMode = ref<'code' | 'password'>(route.query.mode === 'password' ? 'password' : 'code')
const loginPassword = ref('')

const needsHumanVerification = ref(false)
const showHumanVerification = ref(false)
const verificationTicket = ref('')
let verificationExpiresAt = 0

function openHumanVerification(): void {
  verificationTicket.value = ''
  verificationExpiresAt = 0
  showHumanVerification.value = true
}

function handleHumanVerified(result: HumanVerifyResponse): void {
  verificationTicket.value = result.verification_token
  verificationExpiresAt = Date.now() + result.expires_in * 1000
  showHumanVerification.value = false
  errorMessage.value = ''
  successMessage.value = '验证通过，请输入密码登录。'
}

function switchLoginMode(mode: 'code' | 'password'): void {
  if (sending.value || submitting.value || setupTicket.value || loginMode.value === mode) return
  loginMode.value = mode
  loginPassword.value = ''
  code.value = ''
  errorMessage.value = ''
  successMessage.value = ''
  showHumanVerification.value = false
  needsHumanVerification.value = false
  verificationTicket.value = ''
  verificationExpiresAt = 0
}

watch(email, () => {
  verificationTicket.value = ''
  verificationExpiresAt = 0
  needsHumanVerification.value = false
  showHumanVerification.value = false
})

const { remainingSeconds, startCountdown } = useCountdown()

async function sendCode(): Promise<void> {
  if (sending.value || submitting.value || remainingSeconds.value > 0) return

  errorMessage.value = ''
  successMessage.value = ''
  sending.value = true

  try {
    const result = await requestLoginCode(email.value.trim())

    successMessage.value = result.message
    startCountdown(result.cooldown_seconds)
  } catch (error: unknown) {
    if (isAxiosError(error) && error.response?.status === 429) {
      startCountdown(retryAfterSeconds(error))
    }
    errorMessage.value = requestError(error, '未能确认发送结果，请先检查邮箱，稍后再试。')
  } finally {
    sending.value = false
  }
}

async function submitLogin(): Promise<void> {
  if (sending.value || submitting.value) return
  errorMessage.value = ''
  successMessage.value = ''
  if (loginMode.value === 'password') {
    errorMessage.value = passwordError(loginPassword.value)
    if (errorMessage.value) return
    if (needsHumanVerification.value && (!verificationTicket.value || Date.now() >= verificationExpiresAt)) {
      openHumanVerification()
      return
    }
  }
  const ticket = verificationTicket.value || undefined // 一次性人机验证票据

  verificationTicket.value = ''
  verificationExpiresAt = 0
  submitting.value = true

  try {
    const result =
      loginMode.value === 'password'
        ? await loginByPassword(email.value.trim(), loginPassword.value, ticket)
        : await loginByCode(email.value.trim(), code.value.trim())
    if (result.needs_password) {
      if (!result.setup_ticket) {
        errorMessage.value = '未取得设置密码凭证，请重新验证邮箱。'
        return
      }
      setupTicket.value = result.setup_ticket
      code.value = ''
      successMessage.value = '邮箱验证成功，请设置登录密码。'
      return
    }
    await router.replace(invitationReturnPath(route.query.redirect) ?? '/products')
  } catch (error: unknown) {
    if (isAxiosError<{ detail?: unknown }>(error)) {
      const detail = error.response?.data?.detail

      if (
        typeof detail === 'object' &&
        detail !== null &&
        'code' in detail &&
        detail.code === 'human_verification_required'
      ) {
        needsHumanVerification.value = true
        errorMessage.value = '请完成人机验证后重试。'
        openHumanVerification()
      } else if (typeof detail === 'string') {
        errorMessage.value = detail
      } else if (error.response?.status === 422) {
        errorMessage.value = '请检查邮箱和登录信息的格式。'
      } else {
        errorMessage.value = '未能确认登录结果，请稍后重试。'
      }
    } else {
      errorMessage.value = '未能确认登录结果，请稍后重试。'
    }
  } finally {
    loginPassword.value = ''
    submitting.value = false
  }
}

async function submitPassword(): Promise<void> {
  if (submitting.value) return
  errorMessage.value = ''
  successMessage.value = ''
  errorMessage.value = passwordError(password.value)
  if (errorMessage.value) return
  if (password.value !== confirmPassword.value) {
    errorMessage.value = '两次输入的密码不一致。'
    return
  }
  submitting.value = true
  try {
    await setupPassword(setupTicket.value, password.value)
    password.value = ''
    confirmPassword.value = ''
    setupTicket.value = ''
    await router.replace(invitationReturnPath(route.query.redirect) ?? '/products')
  } catch (error: unknown) {
    if (isAxiosError<{ detail?: unknown }>(error) && typeof error.response?.data.detail === 'string') {
      errorMessage.value = error.response.data.detail
      if (error.response.status === 400 || error.response.status === 403) {
        setupTicket.value = ''
        password.value = ''
        confirmPassword.value = ''
      }
    } else {
      errorMessage.value = '未能确认保存结果，请重新验证邮箱后继续。'
    }
  } finally {
    submitting.value = false
  }
}

function cancelSetup(): void {
  if (submitting.value) return
  setupTicket.value = ''
  password.value = ''
  confirmPassword.value = ''
  code.value = ''
  errorMessage.value = ''
  successMessage.value = '下次验证邮箱后可以继续设置密码。'
}
</script>

<template>
  <AuthLayout :title="setupTicket ? '设置密码' : '登录'">
    <p v-if="$route.query.reason === 'auth-unavailable'" class="request-error" role="alert">
      暂时无法确认登录状态，请检查网络或后端服务后重试。
    </p>

    <div v-if="!setupTicket" class="login-modes" role="group" aria-label="登录方式">
      <button
        type="button"
        :aria-pressed="loginMode === 'code'"
        :disabled="sending || submitting"
        @click="switchLoginMode('code')"
      >
        <AuthIcon name="mail" />验证码登录
      </button>
      <button
        type="button"
        :aria-pressed="loginMode === 'password'"
        :disabled="sending || submitting"
        @click="switchLoginMode('password')"
      >
        <AuthIcon name="lock" />密码登录
      </button>
    </div>
    <p v-if="errorMessage" class="request-error" role="alert">{{ errorMessage }}</p>
    <p v-if="successMessage" class="request-success" role="status">{{ successMessage }}</p>
    <button
      v-if="needsHumanVerification && !verificationTicket && loginMode === 'password'"
      class="verification-trigger"
      type="button"
      :disabled="submitting"
      @click="openHumanVerification"
    >
      完成人机验证
    </button>

    <PasswordSetupForm
      v-if="setupTicket"
      v-model:password="password"
      v-model:confirm-password="confirmPassword"
      :submitting="submitting"
      @submit="submitPassword"
      @cancel="cancelSetup"
    />
    <CodeLoginForm
      v-else-if="loginMode === 'code'"
      v-model:email="email"
      v-model:code="code"
      :sending="sending"
      :submitting="submitting"
      :remaining-seconds="remainingSeconds"
      @submit="submitLogin"
      @send="sendCode"
    />
    <PasswordLoginForm
      v-else
      v-model:email="email"
      v-model:password="loginPassword"
      :submitting="submitting"
      @submit="submitLogin"
    />
    <template #overlay>
      <SliderVerification
        v-if="showHumanVerification"
        :email="email.trim()"
        @verified="handleHumanVerified"
        @close="showHumanVerification = false"
      />
    </template>
  </AuthLayout>
</template>
