<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { invitationReturnPath } from '../utils/loginRedirect'
const route = useRoute()
const router = useRouter()
</script>
<template>
  <main class="feedback error" role="alert">
    暂时无法确认登录状态，请重试。
    <button @click="router.replace(invitationReturnPath(route.query.redirect) ?? '/products')">重试</button>
  </main>
</template>
