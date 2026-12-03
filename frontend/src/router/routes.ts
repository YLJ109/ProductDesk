import KnowledgeBasesView from '../views/KnowledgeBasesView.vue'
import DocumentsView from '../views/DocumentsView.vue'
import type { RouteRecordRaw } from 'vue-router'
import InvitationAcceptView from '../views/InvitationAcceptView.vue'
import ProductsView from '../views/ProductsView.vue'
import LoginView from '../views/LoginView.vue'
import PasswordResetView from '../views/PasswordResetView.vue'
import ConversationsView from '../views/ConversationsView.vue'

// 页面地址与布局配置；登录检查统一放在 index.ts。
export const routes: RouteRecordRaw[] = [
  {
    path: '/auth-unavailable',
    name: 'auth-unavailable',
    component: () => import('../views/AuthUnavailableView.vue'),
    meta: { title: '连接失败' },
  },
  {
    path: '/platform/models',
    name: 'platform-models',
    component: () => import('../views/PlatformModelsView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '模型配置' },
  },
  {
    path: '/w/:workspaceId/usage',
    name: 'workspace-usage',
    component: () => import('../views/WorkspaceUsageView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '模型用量' },
  },
  {
    path: '/platform/audits',
    name: 'platform-audits',
    component: () => import('../views/PlatformMetadataView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '平台操作审计' },
  },
  {
    path: '/platform/workspaces',
    name: 'platform-workspaces',
    component: () => import('../views/PlatformMetadataView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '平台空间管理' },
  },
  {
    path: '/platform/tasks',
    name: 'platform-tasks',
    component: () => import('../views/PlatformMetadataView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '平台运行任务' },
  },
  {
    path: '/platform/users',
    name: 'platform-users',
    component: () => import('../views/PlatformUsersView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '平台账号管理' },
  },
  {
    path: '/w/:workspaceId/products/:productId',
    name: 'product-detail',
    component: () => import('../views/ProductDetailView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '产品详情' },
  },
  {
    path: '/w/:workspaceId/tickets',
    name: 'workspace-tickets',
    component: () => import('../views/TicketsView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '售后工单' },
  },
  {
    path: '/w/:workspaceId/manage/:tab?',
    name: 'workspace-manage',
    component: () => import('../views/WorkspaceManageView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '空间管理' },
  },
  {
    path: '/me',
    name: 'profile',
    component: () => import('../views/ProfileView.vue'),
    meta: { requiresAuth: true, layout: 'workspace', title: '我的' },
  },
  {
    path: '/support/knowledge',
    alias: '/chat/knowledge',
    name: 'knowledge-chat',
    component: ConversationsView,
    meta: { requiresAuth: true, layout: 'workspace', title: '智能助手' },
  },
  {
    path: '/support',
    alias: '/chat/agent',
    name: 'agent-chat',
    component: ConversationsView,
    meta: { requiresAuth: true, layout: 'workspace', title: '智能助手' },
  },
  {
    path: '/w/:workspaceId/knowledge/:knowledgeBaseId/documents',
    name: 'knowledge-documents',
    component: DocumentsView,
    meta: { requiresAuth: true, layout: 'workspace', title: '文档' },
  },
  {
    path: '/knowledge',
    name: 'knowledge',
    component: KnowledgeBasesView,
    meta: { requiresAuth: true, layout: 'workspace', title: '知识库' },
  },
  {
    path: '/w/:workspaceId/knowledge',
    name: 'workspace-knowledge',
    component: KnowledgeBasesView,
    meta: { requiresAuth: true, layout: 'workspace', title: '知识库' },
  },
  {
    path: '/invitations/:token',
    name: 'invitation-accept',
    component: InvitationAcceptView,
    meta: { requiresAuth: true, title: '工作空间邀请' },
  },
  {
    path: '/login',
    name: 'login',
    component: LoginView,
    meta: { title: '登录' },
  },
  {
    path: '/',
    redirect: '/products',
  },

  {
    path: '/forgot-password',
    name: 'password-reset',
    component: PasswordResetView,
    meta: { title: '重置密码' },
  },
  {
    path: '/products',
    name: 'products',
    component: ProductsView,

    meta: { requiresAuth: true, layout: 'workspace', title: '产品管理' },
  },
  {
    path: '/w/:workspaceId/products', // :workspaceId 表示可变化的空间编号
    name: 'workspace-products', // 路由名称，供代码跳转使用
    component: ProductsView, // 复用现有产品页面
    meta: { requiresAuth: true, layout: 'workspace', title: '产品管理' }, // 要求登录
  },
]
