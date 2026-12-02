<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AppHeader from './components/layout/AppHeader.vue'
import AppSidebar from './components/layout/AppSidebar.vue'
import AppContent from './components/layout/AppContent.vue'

const route = useRoute()
const pageBusy = ref(false)
const loggingOut = ref(false)
// 退出会卸载页头，不能依赖已卸载子组件的 finally 事件解除全局锁定。
watch(
  () => route.meta.layout,
  (layout) => {
    if (layout !== 'workspace') {
      loggingOut.value = false
      pageBusy.value = false
    }
  },
  { flush: 'sync' },
)
</script>

<template>
  <div
    v-if="route.meta.layout === 'workspace'"
    class="app-shell"
    :class="{ 'chat-shell': route.name === 'agent-chat' || route.name === 'knowledge-chat' }"
    :inert="loggingOut"
  >
    <AppHeader :busy="pageBusy" @logging-out="loggingOut = $event" />
    <div class="shell-body">
      <AppSidebar />
      <AppContent @busy-change="pageBusy = $event" />
    </div>
  </div>
  <RouterView v-else />
</template>

<style scoped>
.app-shell {
  height: 100dvh;
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  grid-template-rows: 54px minmax(0, 1fr);
  overflow: hidden;
  background: var(--surface);
}
.shell-body {
  display: contents;
}
.app-shell > :deep(.topbar) {
  grid-column: 2;
  grid-row: 1;
}
.shell-body > :deep(.sidebar) {
  grid-column: 1;
  grid-row: 1 / 3;
}
.shell-body > :deep(main) {
  grid-column: 2;
  grid-row: 2;
}
.chat-shell :deep(.content) {
  padding: 0;
  overflow: hidden;
}
@media (max-width: 900px) and (min-width: 641px) {
  .app-shell {
    grid-template-columns: 164px minmax(0, 1fr);
  }
}
@media (max-width: 640px) {
  .app-shell {
    display: flex;
    flex-direction: column;
  }
  .shell-body > :deep(.sidebar) {
    grid-column: 1;
    grid-row: 2;
  }
  .chat-shell > :deep(.topbar) {
    display: none;
  }
  .shell-body {
    display: grid;
    flex: 1;
    min-height: 0;
    grid-template-columns: 1fr;
    grid-template-rows: minmax(0, 1fr) auto;
  }
  .shell-body > :deep(main) {
    grid-column: 1;
    grid-row: 1;
  }
}
</style>
