import KnowledgeBasesView from '../views/KnowledgeBasesView.vue'
import DocumentsView from '../views/DocumentsView.vue'
import type { RouteRecordRaw } from 'vue-router'
import InvitationAcceptView from '../views/InvitationAcceptView.vue'
import ProductsView from '../views/ProductsView.vue'
import LoginView from '../views/LoginView.vue'
import PasswordResetView from '../views/PasswordResetView.vue'

// 页面地址与布局配置；登录检查统一放在 index.ts。
export const routes: RouteRecordRaw[] = [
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
