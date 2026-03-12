import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'

const routes = [
  { path: '/', redirect: '/dashboard' },
  { path: '/login', name: 'Login', component: () => import('@/views/LoginView.vue'), meta: { public: true, title: '登录' } },
  { path: '/dashboard', name: 'Dashboard', component: () => import('@/views/DashboardView.vue'), meta: { title: '用量看板' } },
  { path: '/quota', name: 'Quota', component: () => import('@/views/QuotaView.vue'), meta: { title: '配额总览' } },
  { path: '/accounts', name: 'Accounts', component: () => import('@/views/AccountsView.vue'), meta: { title: 'Copilot 账号' } },
  { path: '/keys', name: 'ApiKeys', component: () => import('@/views/ApiKeysView.vue'), meta: { title: 'API Keys' } },
  { path: '/add-account', name: 'AddAccount', component: () => import('@/views/AddAccountView.vue'), meta: { title: '添加账号' } },
  { path: '/api-docs', name: 'ApiDocs', component: () => import('@/views/ApiDocsView.vue'), meta: { title: '使用文档', public: true } },
  { path: '/logs', name: 'Logs', component: () => import('@/views/LogsView.vue'), meta: { title: '调用日志' } },
  { path: '/admin', name: 'Admin', component: () => import('@/views/AdminView.vue'), meta: { title: '管理面板', admin: true } },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.isLoggedIn) return '/login'
  if (to.meta.admin && !auth.isAdmin) return '/dashboard'
})

router.afterEach((to) => {
  document.title = to.meta?.title ? `${to.meta.title} · Copilot Hub` : 'Copilot Hub'
})

export default router
