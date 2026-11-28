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
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: auto;
  padding: 28px;
}
.content > :deep(section) {
  flex: 1;
  min-height: 0;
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
