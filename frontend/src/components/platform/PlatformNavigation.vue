<template>
  <nav class="platform-navigation" aria-label="平台管理分类">
    <RouterLink :to="{ name: 'platform-users' }">账号</RouterLink>
    <RouterLink :to="{ name: 'platform-workspaces' }">空间</RouterLink>
    <RouterLink :to="{ name: 'platform-tasks' }">运行任务</RouterLink>
    <RouterLink :to="{ name: 'platform-audits' }">操作审计</RouterLink>
    <RouterLink :to="{ name: 'platform-models' }">模型配置</RouterLink>
  </nav>
</template>
<style scoped>
.platform-navigation {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  border-bottom: 1px solid var(--border);
}
a {
  padding: 0 0 12px;
  color: var(--muted);
  text-decoration: none;
  border-bottom: 2px solid transparent;
}
a.router-link-active {
  color: var(--primary);
  border-bottom-color: var(--primary);
}
</style>
