<script setup lang="ts">
import AuthIcon from '../components/AuthIcon.vue'
import { onBeforeUnmount, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { requestPasswordResetCode, resetPassword } from '../api/auth'
import { passwordError } from '../utils/password'

// 【新增】这里只安排页面交互；HTTP 请求仍放在 api/auth.ts。
const router = useRouter()
const email = ref('')
const emailInput = ref<HTMLInputElement | null>(null)
const code = ref('')
const password = ref('')
const confirmPassword = ref('')
const sending = ref(false)
const submitting = ref(false)
const completed = ref(false)
const errorMessage = ref('')
const successMessage = ref('')
const remainingSeconds = ref(0)
let countdownTimer: ReturnType<typeof setInterval> | undefined

// 按截止时间计算剩余秒数，页面切到后台后也不依赖定时器执行次数。
function startCountdown(seconds: number): void {
  if (countdownTimer !== undefined) clearInterval(countdownTimer)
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
  password.value = ''
  confirmPassword.value = ''
})

// 后端 detail 可能是字符串或校验错误数组，只把明确的文字展示给用户。
function requestError(error: unknown, fallback: string): string {
  if (isAxiosError<{ detail?: unknown }>(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (error.response?.status === 422) return '请检查邮箱、六位验证码和新密码格式。'
  }
  return fallback
}

async function sendResetCode(): Promise<void> {
  if (sending.value || submitting.value || completed.value || remainingSeconds.value > 0) return
  // 发送验证码时只检查邮箱，不要求先填写新密码或验证码。
  if (!emailInput.value?.reportValidity()) return
  errorMessage.value = ''
  successMessage.value = ''
  sending.value = true
  try {
    const result = await requestPasswordResetCode(email.value.trim())
    successMessage.value = result.message
    startCountdown(result.cooldown_seconds)
  } catch (error: unknown) {
    // 刷新页面后本地计时会丢失，服务端发送冷却仍然生效。
    if (isAxiosError(error) && error.response?.status === 429) startCountdown(60)
    errorMessage.value = requestError(error, '未能确认发送结果，请先检查邮箱，稍后再试。')
  } finally {
    sending.value = false
  }
}

async function submitReset(): Promise<void> {
  if (sending.value || submitting.value || completed.value) return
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
    const result = await resetPassword({
      email: email.value.trim(),
      code: code.value.trim(),
      // 密码不 trim，不进入 URL、日志或本地存储。
      password: password.value,
    })
    completed.value = true
    successMessage.value = result.message
    // 只在服务端确认成功后返回密码登录，不自动签发登录身份。
    await router.replace({ name: 'login', query: { mode: 'password', passwordReset: 'success' } })
  } catch (error: unknown) {
    errorMessage.value = completed.value
      ? '密码已重置，请点击下方链接返回登录。'
      : requestError(error, '未能确认重置结果，请尝试使用新密码登录；如失败，请重新获取验证码。')
  } finally {
    // 请求结束即清除两次密码输入；验证码错误时仍可重新填写密码提交。
    password.value = ''
    confirmPassword.value = ''
    submitting.value = false
  }
}
</script>

<template>
  <main class="reset-page">
    <div class="reset-content">
      <div class="reset-brand"><img class="brand-logo" src="/brand-logo.png" alt="" width="36" height="36"><span>产品工作台</span></div>
      <section class="reset-card" aria-labelledby="reset-title">
        <h1 id="reset-title">重置密码</h1>
        <p v-if="errorMessage" class="notice error" role="alert">{{ errorMessage }}</p>
        <p v-if="successMessage" class="notice success" role="status">{{ successMessage }}</p>

        <form :aria-busy="sending || submitting" @submit.prevent="submitReset">
          <fieldset :disabled="sending || submitting || completed">
            <legend class="sr-only">邮箱验证码与新密码</legend>
            <div class="field">
              <label for="reset-email"><AuthIcon name="mail" />邮箱地址</label>
              <input id="reset-email" ref="emailInput" v-model="email" name="email" type="email" autocomplete="email" required maxlength="254" placeholder="请输入邮箱">
            </div>
            <div class="field">
              <label for="reset-code"><AuthIcon name="shield" />重置验证码</label>
              <div class="code-row">
                <input id="reset-code" v-model="code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" required minlength="6" maxlength="6" pattern="[0-9]{6}" placeholder="六位验证码">
                <button type="button" :disabled="remainingSeconds > 0" @click="sendResetCode">{{ sending ? '发送中…' : remainingSeconds > 0 ? `${remainingSeconds} 秒后重发` : '获取验证码' }}</button>
              </div>
            </div>
            <div class="field">
              <label for="reset-password"><AuthIcon name="lock" />新密码</label>
              <input id="reset-password" v-model="password" name="new-password" type="password" autocomplete="new-password" required>
            </div>
            <div class="field">
              <label for="reset-confirm-password"><AuthIcon name="lock" />确认新密码</label>
              <input id="reset-confirm-password" v-model="confirmPassword" name="confirm-password" type="password" autocomplete="new-password" required>
            </div>
            <button class="primary-button" type="submit">{{ submitting ? '正在重置…' : '重置密码并返回登录' }}</button>
          </fieldset>
        </form>
      </section>
      <RouterLink v-if="!sending && !submitting" class="back-link" :to="{ name: 'login', query: { mode: 'password' } }">返回密码登录</RouterLink>
    </div>
  </main>
</template>

<style src="../auth.css"></style>
