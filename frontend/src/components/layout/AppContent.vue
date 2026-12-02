<script setup lang="ts">
import { RouterView } from 'vue-router'
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
</script>

<template>
  <main class="content">
    <RouterView v-slot="{ Component, route }">
      <KeepAlive include="ConversationsView" :max="2">
        <component
          :is="Component"
          :key="route.name === 'product-detail' ? route.path : String(route.name)"
          @busy-change="emit('busyChange', $event)"
        />
      </KeepAlive>
    </RouterView>
  </main>
</template>

<style scoped>
.content {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: auto;
  padding: var(--page-padding);
}
.content > :deep(section) {
  flex: 1;
  min-height: 0;
}
</style>
