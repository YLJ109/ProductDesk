<script setup lang="ts">
import AuthIcon from '../components/AuthIcon.vue'
// ref：创建响应式变量，变量变化后，页面会更新。
import { onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

// 判断捕获的错误是否来自 Axios 请求。
import { isAxiosError } from 'axios'

// 上一步手敲的发送验证码函数。
import { loginByCode, loginByPassword, requestLoginCode, setupPassword } from '../api/auth'
import SliderVerification from '../components/SliderVerification.vue'
import { passwordError } from '../utils/password'
import type { HumanVerifyResponse } from '../types/humanVerification'


// 【新增】路由只传递展示状态，不传递邮箱验证码或密码。
const route = useRoute()

// email：用户输入的邮箱。
const email = ref('')

// 保存页面上的邮箱输入框，方便调用浏览器的格式校验。
const emailInput = ref<HTMLInputElement | null>(null)

// sending：是否正在发送，用于防止重复点击。
const sending = ref(false)

// 分开保存错误提示和成功提示。
const errorMessage = ref('')
const successMessage = ref(route.query.passwordReset === 'success' ? '密码已重置，请使用新密码登录。' : '')

// 【新增】验证码登录与首次设置密码的页面状态。
const router = useRouter()
const code = ref('')
const submitting = ref(false)
// 凭证只放内存；非空时切换到设置密码表单。
const setupTicket = ref('')
const password = ref('')
const confirmPassword = ref('')

// 【新增】登录方式的字面量联合类型：只允许验证码或密码两种模式。
// 登录密码与首次设置的新密码分开保存，避免切换表单时混用。
const loginMode = ref<'code' | 'password'>(route.query.mode === 'password' ? 'password' : 'code')
const loginPassword = ref('')

// 【新增】是否需要验证由后端错误决定，不在前端自己计算三次失败。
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
  // 只接受验证接口返回的短期票据；不写入本地存储。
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
  // 不重置发送冷却，切换方式不能绕过验证码发送限制。
}

// 修改邮箱后，旧邮箱的验证结果不能跟随到新账号。
watch(email, () => {
  verificationTicket.value = ''
  verificationExpiresAt = 0
  needsHumanVerification.value = false
  showHumanVerification.value = false
})

// 【新增】剩余冷却秒数；页面离开后清理定时器。
const remainingSeconds = ref(0)
let countdownTimer: ReturnType<typeof setInterval> | undefined

function startCountdown(seconds: number): void {
  if (countdownTimer !== undefined) clearInterval(countdownTimer)

  // 按结束时刻计算秒数，避免后台定时器变慢导致计时偏差。
  const deadline = Date.now() + seconds * 1000
  remainingSeconds.value = seconds
  countdownTimer = setInterval(() => {
    remainingSeconds.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
    if (remainingSeconds.value === 0) {
      clearInterval(countdownTimer)
      countdownTimer = undefined
    }
  }, 1000)
}

onBeforeUnmount(() => {
  if (countdownTimer !== undefined) clearInterval(countdownTimer)
})

async function sendCode(): Promise<void> {
  if (sending.value || submitting.value || remainingSeconds.value > 0) return

  // reportValidity：检查 required、type="email" 等规则。
  // 不符合规则时，浏览器显示提示，函数直接结束。
  if (!emailInput.value?.reportValidity()) return

  errorMessage.value = ''
  successMessage.value = ''
  sending.value = true

  try {
    // trim：去掉邮箱首尾空白，不改变原始输入框内容。
    const result = await requestLoginCode(email.value.trim())

    successMessage.value = result.message
    startCountdown(result.cooldown_seconds)
  } catch (error: unknown) {
    // 刷新页面会丢失本地计时，但后端冷却仍然有效。
    if (isAxiosError(error) && error.response?.status === 429) {
      startCountdown(60)
    }
    // 只读取字符串形式的 detail，不直接显示整个错误对象。
    if (isAxiosError<{ detail?: unknown }>(error) && typeof error.response?.data.detail === 'string') {
      errorMessage.value = error.response.data.detail
    } else {
      // 网络超时不代表邮件一定没发出，不自动重复发送。
      errorMessage.value = '未能确认发送结果，请先检查邮箱，稍后再试。'
    }
  } finally {
    // 成功或失败都会执行，让按钮恢复可操作。
    sending.value = false
  }
}

// 【修改】按当前方式登录；验证码登录仍支持新账号首次设置密码。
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
  const ticket = verificationTicket.value || undefined
  // 本次请求携带后即清除前端副本，服务端也只允许消费一次。
  verificationTicket.value = ''
  verificationExpiresAt = 0
  submitting.value = true

  try {
    // 邮箱去掉首尾空白；密码保持原样，不执行 trim。
    const result = loginMode.value === 'password'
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
    await router.replace('/products')
  } catch (error: unknown) {
    if (isAxiosError<{ detail?: unknown }>(error)) {
      const detail = error.response?.data?.detail
      // 第三次失败使用结构化错误；不要把整个对象直接显示到页面。
      if (typeof detail === 'object' && detail !== null && 'code' in detail && detail.code === 'human_verification_required') {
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
    // 每次请求结束清除页面内存中的登录密码，不写入本地存储。
    loginPassword.value = ''
    submitting.value = false
  }
}

// 【新增】保存首次密码；不能对密码 trim，首尾空格也是密码的一部分。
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
    await router.replace('/products')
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

// 【新增】取消设置后重新验证邮箱，不保留密码或临时凭证。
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
  <main class="login-page">
    <div class="login-content">
      <div class="login-brand">
        <img class="brand-logo" src="/brand-logo.png" alt="" width="36" height="36">
        <span>产品工作台</span>
      </div>

      <section class="login-card" aria-labelledby="login-title">
        <h1 id="login-title">{{ setupTicket ? '设置密码' : '登录' }}</h1>
        <p v-if="$route.query.reason === 'auth-unavailable'" class="request-error" role="alert">
  暂时无法确认登录状态，请检查网络或后端服务后重试。
</p>
        <!-- 【新增】普通按钮切换方式；请求中或首次设置密码时不允许切换。 -->
        <div v-if="!setupTicket" class="login-modes" role="group" aria-label="登录方式">
          <button type="button" :aria-pressed="loginMode === 'code'" :disabled="sending || submitting" @click="switchLoginMode('code')"><AuthIcon name="mail" />验证码登录</button>
          <button type="button" :aria-pressed="loginMode === 'password'" :disabled="sending || submitting" @click="switchLoginMode('password')"><AuthIcon name="lock" />密码登录</button>
        </div>
        <p v-if="errorMessage" class="request-error" role="alert">{{ errorMessage }}</p>
        <p v-if="successMessage" class="request-success" role="status">{{ successMessage }}</p>
        <button v-if="needsHumanVerification && !verificationTicket && loginMode === 'password'" class="verification-trigger" type="button" :disabled="submitting" @click="openHumanVerification">完成人机验证</button>
        <form v-if="!setupTicket" class="login-form" :aria-busy="sending || submitting" @submit.prevent="submitLogin">
          <div class="field">
            <label for="login-email"><AuthIcon name="mail" />邮箱地址</label>
            <input id="login-email" ref="emailInput" v-model="email" name="email" type="email" autocomplete="email" required maxlength="254" :disabled="sending || submitting" placeholder="请输入邮箱">
          </div>

          <div v-if="loginMode === 'code'" class="field">
            <label for="login-code"><AuthIcon name="shield" />邮箱验证码</label>
            <div class="code-row">
              <input id="login-code" v-model="code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" required minlength="6" maxlength="6" pattern="[0-9]{6}" :disabled="sending || submitting" placeholder="六位验证码">
              <button class="send-code" type="button" :disabled="sending || submitting || remainingSeconds > 0" @click="sendCode">
                {{ sending ? '发送中…' : remainingSeconds > 0 ? `${remainingSeconds} 秒后重发` : '获取验证码' }}
              </button>
            </div>
          </div>

          <!-- 【新增】密码登录只校验已有账号，不会自动注册。 -->
          <div v-else class="field">
            <label for="login-password"><AuthIcon name="lock" />登录密码</label>
            <input id="login-password" v-model="loginPassword" name="password" type="password" autocomplete="current-password" required :disabled="submitting" placeholder="请输入密码">
            <!-- 【新增】只在没有请求进行时允许离开，防止中途丢失请求结果。 -->
          </div>

          <RouterLink v-if="!sending && !submitting" class="forgot-link" :to="{ name: 'password-reset' }">忘记密码？</RouterLink>
          <button class="login-submit" type="submit" :disabled="sending || submitting">{{ submitting ? '验证中…' : '登录' }}<AuthIcon name="arrow" /></button>
        </form>

        <form v-else class="login-form" :aria-busy="submitting" @submit.prevent="submitPassword">
          <div class="field">
            <label for="setup-password"><AuthIcon name="lock" />设置登录密码</label>
            <input id="setup-password" v-model="password" type="password" autocomplete="new-password" required :disabled="submitting">
          </div>
          <div class="field">
            <label for="confirm-password"><AuthIcon name="lock" />确认密码</label>
            <input id="confirm-password" v-model="confirmPassword" type="password" autocomplete="new-password" required :disabled="submitting">
          </div>
          <button class="login-submit" type="submit" :disabled="submitting">{{ submitting ? '保存中…' : '设置密码并登录' }}</button>
          <button type="button" :disabled="submitting" @click="cancelSetup">返回邮箱验证</button>
        </form>
      </section>

    </div>
    <!-- 服务端确认拼图通过后，组件才会上报一次性验证票据。 -->
    <SliderVerification v-if="showHumanVerification" :email="email.trim()" @verified="handleHumanVerified" @close="showHumanVerification = false" />
  </main>
</template>

<style src="../auth.css"></style>
