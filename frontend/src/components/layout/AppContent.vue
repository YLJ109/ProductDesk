<script setup lang="ts">
import { RouterView } from 'vue-router'
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
</script>

<template>
  <main class="content">
    <RouterView @busy-change="emit('busyChange', $event)" />
  </main>
</template>

<style scoped>
.content {
  min-width: 0;
  padding: 28px;
}
@media (max-width: 900px) {
  .content {
    padding: 20px;
  }
}
@media (max-width: 640px) {
  .content {
    padding: 16px;
  }
}
</style>
