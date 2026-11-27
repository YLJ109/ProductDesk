<script setup lang="ts">
import { invitationReturnPath } from '../utils/loginRedirect'
import AuthLayout from '../components/auth/AuthLayout.vue'
import { useCountdown } from '../composables/useCountdown'
import { requestError, retryAfterSeconds } from '../utils/requestError'
import AuthIcon from '../components/common/AppIcon.vue'
import { onBeforeUnmount, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { requestPasswordResetCode, resetPassword } from '../api/auth'
import { passwordError } from '../utils/password'

const router = useRouter()
const route = useRoute()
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
const { remainingSeconds, startCountdown } = useCountdown()

onBeforeUnmount(() => {
  password.value = ''
  confirmPassword.value = ''
})

async function sendResetCode(): Promise<void> {
  if (sending.value || submitting.value || completed.value || remainingSeconds.value > 0) return

  if (!emailInput.value?.reportValidity()) return
  errorMessage.value = ''
  successMessage.value = ''
  sending.value = true
  try {
    const result = await requestPasswordResetCode(email.value.trim())
    successMessage.value = result.message
    startCountdown(result.cooldown_seconds)
  } catch (error: unknown) {
    if (isAxiosError(error) && error.response?.status === 429) startCountdown(retryAfterSeconds(error))
    errorMessage.value = requestError(
      error,
      '未能确认发送结果，请先检查邮箱，稍后再试。',
      '请检查邮箱、六位验证码和新密码格式。',
    )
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

      password: password.value,
    })
    completed.value = true
    successMessage.value = result.message

    await router.replace({
      name: 'login',
      query: { mode: 'password', passwordReset: 'success', redirect: invitationReturnPath(route.query.redirect) },
    })
  } catch (error: unknown) {
    errorMessage.value = completed.value
      ? '密码已重置，请点击下方链接返回登录。'
      : requestError(
          error,
          '未能确认重置结果，请尝试使用新密码登录；如失败，请重新获取验证码。',
          '请检查邮箱、六位验证码和新密码格式。',
        )
  } finally {
    password.value = ''
    confirmPassword.value = ''
    submitting.value = false
  }
}
</script>

<template>
  <AuthLayout title="重置密码" variant="reset">
    <p v-if="errorMessage" class="notice error" role="alert">{{ errorMessage }}</p>
    <p v-if="successMessage" class="notice success" role="status">{{ successMessage }}</p>

    <form :aria-busy="sending || submitting" @submit.prevent="submitReset">
      <fieldset :disabled="sending || submitting || completed">
        <legend class="sr-only">邮箱验证码与新密码</legend>
        <div class="field">
          <label for="reset-email"><AuthIcon name="mail" />邮箱地址</label>
          <input
            id="reset-email"
            ref="emailInput"
            v-model="email"
            name="email"
            type="email"
            autocomplete="email"
            required
            maxlength="254"
            placeholder="请输入邮箱"
          />
        </div>
        <div class="field">
          <label for="reset-code"><AuthIcon name="shield" />重置验证码</label>
          <div class="code-row">
            <input
              id="reset-code"
              v-model="code"
              name="code"
              type="text"
              inputmode="numeric"
              autocomplete="one-time-code"
              required
              minlength="6"
              maxlength="6"
              pattern="[0-9]{6}"
              placeholder="六位验证码"
            />
            <button type="button" :disabled="remainingSeconds > 0" @click="sendResetCode">
              {{ sending ? '发送中…' : remainingSeconds > 0 ? `${remainingSeconds} 秒后重发` : '获取验证码' }}
            </button>
          </div>
        </div>
        <div class="field">
          <label for="reset-password"><AuthIcon name="lock" />新密码</label>
          <input
            id="reset-password"
            v-model="password"
            name="new-password"
            type="password"
            autocomplete="new-password"
            required
          />
        </div>
        <div class="field">
          <label for="reset-confirm-password"><AuthIcon name="lock" />确认新密码</label>
          <input
            id="reset-confirm-password"
            v-model="confirmPassword"
            name="confirm-password"
            type="password"
            autocomplete="new-password"
            required
          />
        </div>
        <button class="primary-button" type="submit">{{ submitting ? '正在重置…' : '重置密码并返回登录' }}</button>
      </fieldset>
    </form>

    <template #footer>
      <RouterLink
        v-if="!sending && !submitting"
        class="back-link"
        :to="{ name: 'login', query: { mode: 'password', redirect: invitationReturnPath(route.query.redirect) } }"
        >返回密码登录</RouterLink
      >
    </template>
  </AuthLayout>
</template>
