<script setup lang="ts">
import { ref } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AppHeader from './components/layout/AppHeader.vue'
import AppSidebar from './components/layout/AppSidebar.vue'
import AppContent from './components/layout/AppContent.vue'

const route = useRoute()
const pageBusy = ref(false)
const loggingOut = ref(false)
</script>

<template>
  <div v-if="route.meta.layout === 'workspace'" class="app-shell" :inert="loggingOut">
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
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #f5f7fb;
}
.shell-body {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  flex: 1;
  min-height: 0;
}
@media (max-width: 900px) {
  .shell-body {
    grid-template-columns: 172px minmax(0, 1fr);
  }
}
@media (max-width: 640px) {
  .shell-body {
    grid-template-columns: 1fr;
    grid-template-rows: auto 1fr;
    min-height: 0;
  }
}
</style>
