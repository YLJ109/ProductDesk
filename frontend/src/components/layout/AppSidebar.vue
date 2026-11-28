<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import AppIcon from '../common/AppIcon.vue'
const route = useRoute()
// 保留当前空间，避免点击导航后跳回第一个空间。
const workspaceLink = computed(() =>
  typeof route.params.workspaceId === 'string'
    ? { name: 'workspace-products', params: { workspaceId: route.params.workspaceId } }
    : { name: 'products' },
)
const knowledgeLink = computed(() =>
  typeof route.params.workspaceId === 'string'
    ? { name: 'workspace-knowledge', params: { workspaceId: route.params.workspaceId } }
    : { name: 'knowledge' },
)
</script>

<template>
  <aside class="sidebar">
    <nav aria-label="主导航">
      <RouterLink class="nav-item" :to="workspaceLink" active-class="active"
        ><AppIcon name="grid" />工作空间</RouterLink
      >
      <RouterLink
        class="nav-item"
        :class="{ active: route.name === 'knowledge-documents' }"
        :to="knowledgeLink"
        active-class="active"
        ><AppIcon name="book" />知识库</RouterLink
      >
    </nav>
  </aside>
</template>

<style scoped>
.sidebar {
  min-height: 0;
  overflow: auto;
  padding: 24px 14px;
  background: white;
  border-right: 1px solid #e5eaf2;
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
  color: #334155;
}
.nav-item.active {
  background: #edf3ff;
  color: #2459c4;
}
@media (max-width: 640px) {
  .sidebar {
    padding: 10px 16px;
    border-right: none;
    border-bottom: 1px solid #e5eaf2;
  }
  .nav-item {
    display: inline-flex;
    padding: 8px 12px;
  }
}
</style>
