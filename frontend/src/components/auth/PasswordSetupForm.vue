<script setup lang="ts">
import AuthIcon from '../common/AppIcon.vue'
const password = defineModel<string>('password', { required: true })
const confirmPassword = defineModel<string>('confirmPassword', { required: true })
defineProps<{ submitting: boolean }>()
const emit = defineEmits<{ submit: []; cancel: [] }>()
</script>

<template>
  <form class="login-form" :aria-busy="submitting" @submit.prevent="emit('submit')">
    <div class="field">
      <label for="setup-password"><AuthIcon name="lock" />设置登录密码</label>
      <input
        id="setup-password"
        v-model="password"
        type="password"
        autocomplete="new-password"
        required
        :disabled="submitting"
      />
    </div>
    <div class="field">
      <label for="confirm-password"><AuthIcon name="lock" />确认密码</label>
      <input
        id="confirm-password"
        v-model="confirmPassword"
        type="password"
        autocomplete="new-password"
        required
        :disabled="submitting"
      />
    </div>
    <button class="login-submit primary" type="submit" :disabled="submitting">
      {{ submitting ? '保存中…' : '设置密码并登录' }}
    </button>
    <button type="button" :disabled="submitting" @click="emit('cancel')">返回邮箱验证</button>
  </form>
</template>
