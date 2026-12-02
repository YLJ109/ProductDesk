<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useEventListener } from '@vueuse/core'
import { listWorkspaces } from '../../api/workspaces'
import { getCurrentUser } from '../../api/auth'
import type { Workspace } from '../../types/workspace'
import { RouterLink, useRoute } from 'vue-router'
import AppIcon from '../common/AppIcon.vue'
const route = useRoute()
const spaces = ref<Workspace[]>([])
const platformAdmin = ref(false)
onMounted(async () => {
  try {
    platformAdmin.value = (await getCurrentUser()).is_platform_admin === true
  } catch {
    platformAdmin.value = false
  }
})
const remembered = ref('')
const currentWorkspace = computed(() =>
  String(route.params.workspaceId || route.query.workspaceId || remembered.value || spaces.value[0]?.id || 'current'),
)
const managementItems = [
  { tab: 'members', label: '成员管理', icon: 'user' },
  { tab: 'invitations', label: '邀请成员', icon: 'mail' },
] as const
const canManage = computed(() =>
  ['owner', 'admin'].includes(spaces.value.find((item) => item.id === currentWorkspace.value)?.current_role || ''),
)
async function refreshSpaces(): Promise<void> {
  try {
    spaces.value = await listWorkspaces()
  } catch {
    spaces.value = []
  }
}
onMounted(refreshSpaces)
useEventListener(window, 'management-changed', refreshSpaces)
watch(currentWorkspace, (id) => {
  if (id !== 'current') remembered.value = id
})
// 保留当前空间，避免点击导航后跳回第一个空间。
const workspaceLink = computed(() =>
  currentWorkspace.value !== 'current'
    ? { name: 'workspace-products', params: { workspaceId: currentWorkspace.value } }
    : { name: 'products' },
)
const knowledgeLink = computed(() =>
  currentWorkspace.value !== 'current'
    ? { name: 'workspace-knowledge', params: { workspaceId: currentWorkspace.value } }
    : { name: 'knowledge' },
)
</script>

<template>
  <aside class="sidebar">
    <RouterLink class="sidebar-brand" :to="workspaceLink"
      ><img src="/productdesk-mark.svg" alt="" />产品服务工作台</RouterLink
    >
    <nav aria-label="主导航" :class="{ 'has-platform': platformAdmin }">
      <RouterLink
        class="nav-item"
        :class="{ active: route.name === 'product-detail' }"
        :to="workspaceLink"
        active-class="active"
        aria-label="产品"
        ><AppIcon name="box" /><span class="desktop-label">产品资料</span
        ><span class="mobile-label">产品</span></RouterLink
      >
      <RouterLink
        class="nav-item"
        :class="{ active: route.name === 'agent-chat' || route.name === 'knowledge-chat' }"
        :to="{ name: route.name === 'knowledge-chat' ? 'knowledge-chat' : 'agent-chat' }"
        aria-label="智能助手"
        ><AppIcon name="chat" /><span class="desktop-label">智能助手</span
        ><span class="mobile-label">助手</span></RouterLink
      >
      <RouterLink
        class="nav-item"
        :class="{ active: route.name === 'knowledge-documents' }"
        :to="knowledgeLink"
        active-class="active"
        aria-label="知识库"
        ><AppIcon name="book" /><span class="desktop-label">知识库</span
        ><span class="mobile-label">知识</span></RouterLink
      >
      <RouterLink
        class="nav-item"
        :to="{ name: 'workspace-tickets', params: { workspaceId: currentWorkspace } }"
        active-class="active"
        aria-label="售后工单"
        ><AppIcon name="clipboard" /><span class="desktop-label">售后工单</span
        ><span class="mobile-label">工单</span></RouterLink
      >
      <div v-if="canManage" class="management-nav">
        <RouterLink
          class="nav-item"
          :to="{ name: 'workspace-usage', params: { workspaceId: currentWorkspace } }"
          active-class="active"
          ><AppIcon name="layers" />模型用量</RouterLink
        >
        <RouterLink
          v-for="item in managementItems"
          :key="item.tab"
          class="nav-item"
          :class="{ active: route.name === 'workspace-manage' && route.params.tab === item.tab }"
          :to="{ name: 'workspace-manage', params: { workspaceId: currentWorkspace, tab: item.tab } }"
          ><AppIcon :name="item.icon" /><span>{{ item.label }}</span></RouterLink
        >
      </div>
      <RouterLink
        v-if="platformAdmin"
        class="nav-item"
        :class="{ active: String(route.name).startsWith('platform-') }"
        :to="{ name: 'platform-users' }"
        active-class="active"
        ><AppIcon name="user" />平台管理</RouterLink
      >
      <RouterLink class="nav-item account-nav" :to="{ name: 'profile' }" active-class="active" aria-label="我的"
        ><AppIcon name="user" /><span class="desktop-label">个人信息</span
        ><span class="mobile-label">我的</span></RouterLink
      >
    </nav>
  </aside>
</template>
<style scoped>
.sidebar {
  min-height: 0;
  overflow: auto;
  padding: 16px 10px;
  background: #f7f8fa;
  border-right: 1px solid var(--border);
}
.sidebar-brand {
  height: 42px;
  margin-bottom: 20px;
  padding: 0 12px;
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 17px;
  font-weight: 650;
  color: var(--text);
}
.sidebar-brand img {
  width: 24px;
  height: 24px;
}
nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  height: calc(100% - 62px);
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 36px;
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 500;
  color: #525b69;
  text-decoration: none;
}
.nav-item :deep(svg) {
  width: 18px;
  height: 18px;
}
.nav-item:hover {
  color: var(--text);
  background: #eceef2;
}
.nav-item.active {
  color: var(--primary);
  background: var(--primary-soft);
}
.management-nav {
  margin-top: 24px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  display: grid;
  gap: 4px;
}
.account-nav {
  margin-top: auto;
}
.mobile-label {
  display: none;
}
@media (max-width: 640px) {
  .sidebar {
    grid-row: 2;
    padding: 4px 8px calc(4px + env(safe-area-inset-bottom));
    border-right: 0;
    border-top: 1px solid var(--border);
    background: white;
    overflow: visible;
  }
  .sidebar-brand {
    display: none;
  }
  nav {
    height: auto;
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 4px;
  }
  nav.has-platform {
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }
  .nav-item {
    flex-direction: column;
    justify-content: center;
    gap: 3px;
    min-height: 48px;
    padding: 4px 0;
    font-size: 11px;
  }
  .management-nav,
  .desktop-label {
    display: none;
  }
  .mobile-label {
    display: inline;
  }
  .account-nav {
    margin: 0;
  }
}
</style>
