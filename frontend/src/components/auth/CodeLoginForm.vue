<script setup lang="ts">
import { invitationReturnPath } from '../../utils/loginRedirect'
import AuthIcon from '../common/AppIcon.vue'
import { RouterLink } from 'vue-router'

import { ref } from 'vue'
const email = defineModel<string>('email', { required: true })
const code = defineModel<string>('code', { required: true })
defineProps<{ sending: boolean; submitting: boolean; remainingSeconds: number }>()
const emit = defineEmits<{ submit: []; send: [] }>()
const emailInput = ref<HTMLInputElement | null>(null)
function sendCode(): void {
  if (emailInput.value?.reportValidity()) emit('send')
}
</script>

<template>
  <form class="login-form" :aria-busy="sending || submitting" @submit.prevent="emit('submit')">
    <div class="field">
      <label for="login-email"><AuthIcon name="mail" />邮箱地址</label>
      <input
        id="login-email"
        ref="emailInput"
        v-model="email"
        name="email"
        type="email"
        autocomplete="email"
        required
        maxlength="254"
        :disabled="sending || submitting"
        placeholder="请输入邮箱"
      />
    </div>

    <div class="field">
      <label for="login-code"><AuthIcon name="shield" />邮箱验证码</label>
      <div class="code-row">
        <input
          id="login-code"
          v-model="code"
          name="code"
          type="text"
          inputmode="numeric"
          autocomplete="one-time-code"
          required
          minlength="6"
          maxlength="6"
          pattern="[0-9]{6}"
          :disabled="sending || submitting"
          placeholder="六位验证码"
        />
        <button
          class="send-code"
          type="button"
          :disabled="sending || submitting || remainingSeconds > 0"
          @click="sendCode"
        >
          {{ sending ? '发送中…' : remainingSeconds > 0 ? `${remainingSeconds} 秒后重发` : '获取验证码' }}
        </button>
      </div>
    </div>

    <RouterLink
      v-if="!sending && !submitting"
      class="forgot-link"
      :to="{ name: 'password-reset', query: { redirect: invitationReturnPath($route.query.redirect) } }"
      >忘记密码？</RouterLink
    >
    <button class="login-submit primary" type="submit" :disabled="sending || submitting">
      {{ submitting ? '验证中…' : '登录' }}<AuthIcon name="arrow" />
    </button>
  </form>
</template>
