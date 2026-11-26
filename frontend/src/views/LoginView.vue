<script setup lang="ts">
// ref：创建响应式变量，变量变化后，页面会更新。
import { onBeforeUnmount, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

// 判断捕获的错误是否来自 Axios 请求。
import { isAxiosError } from 'axios'

// 上一步手敲的发送验证码函数。
import { loginByCode, requestLoginCode, setupPassword } from '../api/auth'


// email：用户输入的邮箱。
const email = ref('')

// 保存页面上的邮箱输入框，方便调用浏览器的格式校验。
const emailInput = ref<HTMLInputElement | null>(null)

// sending：是否正在发送，用于防止重复点击。
const sending = ref(false)

// 分开保存错误提示和成功提示。
const errorMessage = ref('')
const successMessage = ref('')

// 【新增】验证码登录与首次设置密码的页面状态。
const router = useRouter()
const code = ref('')
const submitting = ref(false)
// 凭证只放内存；非空时切换到设置密码表单。
const setupTicket = ref('')
const password = ref('')
const confirmPassword = ref('')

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

// 【新增】提交邮箱验证码：已有密码则进入产品页，否则先设置密码。
async function submitLogin(): Promise<void> {
  if (sending.value || submitting.value) return
  errorMessage.value = ''
  successMessage.value = ''
  submitting.value = true

  try {
    const result = await loginByCode(email.value.trim(), code.value.trim())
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
    if (isAxiosError<{ detail?: unknown }>(error) && typeof error.response?.data.detail === 'string') {
      errorMessage.value = error.response.data.detail
    } else {
      errorMessage.value = '未能确认登录结果，请重新获取验证码后重试。'
    }
  } finally {
    submitting.value = false
  }
}

// 【新增】保存首次密码；不能对密码 trim，首尾空格也是密码的一部分。
async function submitPassword(): Promise<void> {
  if (submitting.value) return
  errorMessage.value = ''
  successMessage.value = ''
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
        <span class="brand-mark" aria-hidden="true">P</span>
        <span>ProductDesk</span>
      </div>

      <section class="login-card" aria-labelledby="login-title">
        <p class="eyebrow">产品知识与售后工作台</p>
        <h1 id="login-title">{{ setupTicket ? '设置登录密码' : '邮箱验证码登录' }}</h1>
        <p class="login-description">使用工作邮箱，访问你的产品与知识资料。</p>

        <!-- 验证码登录和首次设置密码通过临时凭证切换表单。 -->
        <p v-if="errorMessage" class="request-error" role="alert">{{ errorMessage }}</p>
        <p v-if="successMessage" class="request-success" role="status">{{ successMessage }}</p>
        <form v-if="!setupTicket" class="login-form" :aria-busy="sending || submitting" @submit.prevent="submitLogin">
          <div class="field">
            <label for="login-email">邮箱地址</label>
            <input id="login-email" ref="emailInput" v-model="email" name="email" type="email" autocomplete="email" required maxlength="254" :disabled="sending || submitting" placeholder="name@company.com" aria-describedby="email-help">
            <p id="email-help" class="field-help">请输入你常用的工作邮箱。</p>
          </div>

          <div class="field">
            <label for="login-code">邮箱验证码</label>
            <div class="code-row">
              <input id="login-code" v-model="code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" required minlength="6" maxlength="6" pattern="[0-9]{6}" :disabled="sending || submitting" placeholder="请输入六位验证码" aria-describedby="code-help">
              <button class="send-code" type="button" :disabled="sending || submitting || remainingSeconds > 0" @click="sendCode">
                {{ sending ? '发送中…' : remainingSeconds > 0 ? `${remainingSeconds} 秒后重发` : '获取验证码' }}
              </button>
            </div>
            <p id="code-help" class="field-help">请在邮箱中查看收到的验证码。</p>
          </div>

          <button class="login-submit" type="submit" :disabled="sending || submitting">{{ submitting ? '验证中…' : '登录' }}</button>
        </form>

        <form v-else class="login-form" :aria-busy="submitting" @submit.prevent="submitPassword">
          <div class="field">
            <label for="setup-password">设置登录密码</label>
            <input id="setup-password" v-model="password" type="password" autocomplete="new-password" required minlength="8" maxlength="20" :disabled="submitting" aria-describedby="password-help">
            <p id="password-help" class="field-help">8～20 位，至少包含一个英文字母或英文符号。</p>
          </div>
          <div class="field">
            <label for="confirm-password">确认密码</label>
            <input id="confirm-password" v-model="confirmPassword" type="password" autocomplete="new-password" required minlength="8" maxlength="20" :disabled="submitting">
          </div>
          <button class="login-submit" type="submit" :disabled="submitting">{{ submitting ? '保存中…' : '设置密码并登录' }}</button>
          <button type="button" :disabled="submitting" @click="cancelSetup">返回邮箱验证</button>
        </form>
      </section>

      <RouterLink class="back-link" to="/products">返回产品管理</RouterLink>
    </div>
  </main>
</template>

<style scoped>
.request-error, .request-success { margin: 0 0 20px; padding: 12px; border-radius: 8px; font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
.request-error { color: #991b1b; background: #fef2f2; }
.request-success { color: #166534; background: #f0fdf4; }
/* 本页采用现有页面的文字、背景与蓝色主操作色。 */
.login-page { min-height: 100svh; display: grid; place-items: center; padding: 48px 24px; }
.login-content { width: 100%; max-width: 460px; }
.login-brand { display: flex; align-items: center; justify-content: center; gap: 10px; margin-bottom: 28px; color: #172033; font-size: 20px; font-weight: 700; }
.brand-mark { display: grid; place-items: center; width: 36px; height: 36px; color: white; background: #2459c4; border-radius: 10px; }
.login-card { padding: 36px; border: 1px solid #e2e8f0; border-radius: 16px; background: white; box-shadow: 0 8px 32px #17203306; }
.eyebrow { margin: 0 0 12px; color: #526480; font-size: 13px; }
.login-card h1 { font-size: 25px; line-height: 1.4; }
.login-description { margin: 10px 0 28px; color: #526480; font-size: 14px; line-height: 1.7; }
.login-form { display: flex; flex-direction: column; gap: 22px; }
.field { display: flex; flex-direction: column; gap: 9px; min-width: 0; }
.field label { font-size: 14px; font-weight: 600; }
.field input { width: 100%; min-width: 0; padding: 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: white; color: #172033; font: inherit; font-size: 14px; }
.field input::placeholder { color: #64748b; }
.field input:focus-visible { outline: 3px solid #93c5fd; outline-offset: 2px; }
.field-help { margin: 0; color: #526480; font-size: 12px; line-height: 1.6; }
.code-row { display: flex; gap: 10px; }
.send-code { flex-shrink: 0; font-size: 14px; }
.login-submit { padding: 12px 16px; border-color: #2459c4; background: #2459c4; color: white; font-weight: 600; }
/* 请求期间禁用相关按钮，防止重复提交。 */
.login-form button:disabled { opacity: 0.6; cursor: not-allowed; }
.back-link { display: block; width: fit-content; margin: 24px auto 0; color: #526480; font-size: 14px; text-decoration: none; }
.back-link:hover { color: #2459c4; text-decoration: underline; }
.back-link:focus-visible { outline: 3px solid #93c5fd; outline-offset: 4px; }
@media (max-width: 480px) {
  .login-page { padding: 32px 16px; }
  .login-card { padding: 28px 20px; }
  .code-row { flex-wrap: wrap; }
  .code-row input { flex: 1 1 140px; }
  .send-code { flex: 1 1 auto; }
}
</style>
