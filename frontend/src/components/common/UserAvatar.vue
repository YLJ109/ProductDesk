<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useEventListener } from '@vueuse/core'
import { getCurrentUser } from '../../api/auth'
import AppIcon from './AppIcon.vue'
const props = defineProps<{ source?: string }>()
const url = ref(props.source || '')
watch(
  () => props.source,
  (value) => {
    if (value !== undefined) url.value = value
  },
)
let disposed = false,
  request = 0
async function load(): Promise<void> {
  if (props.source !== undefined) return
  const id = ++request
  try {
    const user = await getCurrentUser()
    if (!disposed && id === request) url.value = user.avatar_url || ''
  } catch {
    if (!disposed && id === request) url.value = ''
  }
}
onMounted(load)
useEventListener(window, 'avatar-changed', load)
onBeforeUnmount(() => {
  disposed = true
})
</script>
<template>
  <span class="user-avatar"
    ><img v-if="url" :src="url" alt="用户头像" @error="url = ''" /><AppIcon v-else name="user"
  /></span>
</template>
<style scoped>
.user-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 50%;
  overflow: hidden;
  background: #edf2fa;
  color: var(--primary);
}
.user-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.user-avatar svg {
  width: 20px;
  height: 20px;
}
</style>
