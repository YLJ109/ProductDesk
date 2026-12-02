<script setup lang="ts">
import { invitationReturnPath } from '../../utils/loginRedirect'
import AuthIcon from '../common/AppIcon.vue'
import { RouterLink } from 'vue-router'

const email = defineModel<string>('email', { required: true })
const loginPassword = defineModel<string>('password', { required: true })
defineProps<{ submitting: boolean }>()
const emit = defineEmits<{ submit: [] }>()
</script>

<template>
  <form class="login-form" :aria-busy="submitting" @submit.prevent="emit('submit')">
    <div class="field">
      <label for="login-email"><AuthIcon name="mail" />邮箱地址</label>
      <input
        id="login-email"
        v-model="email"
        name="email"
        type="email"
        autocomplete="email"
        required
        maxlength="254"
        :disabled="submitting"
        placeholder="请输入邮箱"
      />
    </div>

    <div class="field">
      <label for="login-password"><AuthIcon name="lock" />登录密码</label>
      <input
        id="login-password"
        v-model="loginPassword"
        name="password"
        type="password"
        autocomplete="current-password"
        required
        :disabled="submitting"
        placeholder="请输入密码"
      />
    </div>

    <RouterLink
      v-if="!submitting"
      class="forgot-link"
      :to="{ name: 'password-reset', query: { redirect: invitationReturnPath($route.query.redirect) } }"
      >忘记密码？</RouterLink
    >
    <button class="login-submit primary" type="submit" :disabled="submitting">
      {{ submitting ? '验证中…' : '登录' }}<AuthIcon name="arrow" />
    </button>
  </form>
</template>
