<script setup>
import { ref, computed, onMounted, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import { useAccountsStore } from '@/stores/accounts.js'
import {
  LayoutDashboard, Server, Key, UserPlus, BookOpen,
  ShieldCheck, Menu, X, LogOut, ChevronDown, User, Settings, Gauge, ScrollText,
} from 'lucide-vue-next'
import CopilotIcon from '@/components/CopilotIcon.vue'
import CopilotHubLogo from '@/components/CopilotHubLogo.vue'
import ToastContainer from '@/components/ToastContainer.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import UserProfileModal from '@/components/UserProfileModal.vue'
import { confirmDialogRef } from '@/composables/useConfirm.js'

const route  = useRoute()
const router = useRouter()
const auth   = useAuthStore()
const accountsStore = useAccountsStore()

const sidebarOpen  = ref(false)
const userMenuOpen = ref(false)
const profileOpen  = ref(false)
const confirmDialogInst = ref(null)
watchEffect(() => { if (confirmDialogRef) confirmDialogRef.value = confirmDialogInst.value })

const navLinks = computed(() => {
  const base = [
    { to: '/dashboard',   label: '用量看板',     icon: LayoutDashboard },
    { to: '/accounts',    label: 'Copilot 账号',  icon: Server },
    { to: '/quota',       label: '配额总览',      icon: Gauge },
    { to: '/keys',        label: 'API Keys',      icon: Key },
    { to: '/logs',        label: '调用日志',      icon: ScrollText },
    { to: '/add-account', label: '添加账号',      icon: UserPlus },
    { to: '/api-docs',    label: '使用文档',      icon: BookOpen },
  ]
  if (auth.isAdmin) base.push({ to: '/admin', label: '管理面板', icon: ShieldCheck })
  return base
})

onMounted(async () => {
  if (auth.isLoggedIn) {
    await auth.fetchMe()
    accountsStore.init()
  }
})

async function handleLogout() {
  accountsStore.destroy()
  await auth.doLogout()
  router.push('/login')
  userMenuOpen.value = false
}

const avatarLetter = computed(() =>
  (auth.displayName || auth.username || '?')[0].toUpperCase()
)
/* deterministic hue from username */
const avatarHue = computed(() => {
  let h = 0
  for (const c of (auth.username || '')) h = (h * 31 + c.charCodeAt(0)) % 360
  return h
})
</script>

<template>
  <div class="flex min-h-screen bg-void">

    <!-- ══ Full-bleed routes (login, api-docs guest) ═══════════ -->
    <template v-if="route.path === '/login'">
      <router-view />
    </template>

    <!-- ══ App shell ════════════════════════════════════════════ -->
    <template v-else>

    <!-- Mobile overlay -->
    <Transition name="overlay">
      <div v-if="sidebarOpen" class="fixed inset-0 z-20 bg-black/60 backdrop-blur-sm lg:hidden"
           @click="sidebarOpen = false" />
    </Transition>

    <!-- ══ Sidebar ══════════════════════════════════════════════════ -->
    <aside :class="[
      'fixed inset-y-0 left-0 z-30 w-[260px] flex flex-col',
      'bg-surface border-r border-white/5',
      'transition-transform duration-300 ease-in-out',
      sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0',
    ]">

      <!-- Logo -->
      <div class="h-[72px] flex items-center gap-3 px-5 border-b border-white/5 flex-shrink-0">
        <!-- Hub logo: three copilots -->
        <CopilotHubLogo cls="h-7 flex-shrink-0" sty="color:#ffffff;" />
        <div class="flex-1 min-w-0">
          <p class="text-white text-[15px] font-semibold tracking-wide leading-none">Copilot Hub</p>
          <p class="text-white/25 text-[11px] mt-1 tracking-wider uppercase leading-none">Lab Gateway</p>
        </div>
        <button class="lg:hidden text-white/30 hover:text-white/70 p-1.5 transition-colors rounded-lg" @click="sidebarOpen=false">
          <X class="w-5 h-5" />
        </button>
      </div>

      <!-- Nav -->
      <nav class="flex-1 py-4 overflow-y-auto px-3">
        <template v-if="auth.isLoggedIn">
          <router-link v-for="link in navLinks" :key="link.to" :to="link.to"
            :class="['flex items-center gap-3.5 px-4 py-3 rounded-xl text-sm font-medium transition-all duration-150 group mb-0.5',
              route.path === link.to ? 'nav-active' : 'nav-inactive']"
            @click="sidebarOpen=false"
          >
            <component :is="link.icon" :class="['w-4.5 h-4.5 flex-shrink-0 transition-colors',
              route.path === link.to ? 'text-neon' : 'opacity-50 group-hover:opacity-80']" />
            {{ link.label }}
          </router-link>
        </template>
        <template v-else>
          <router-link to="/api-docs"
            class="flex items-center gap-3.5 px-4 py-3 rounded-xl text-sm font-medium nav-inactive transition-all"
            @click="sidebarOpen=false">
            <BookOpen class="w-4.5 h-4.5 opacity-50" />使用文档
          </router-link>
        </template>
      </nav>

      <!-- User section -->
      <div class="p-4 border-t border-white/5 flex-shrink-0">
        <template v-if="auth.isLoggedIn">
          <div class="relative">
            <button @click="userMenuOpen = !userMenuOpen"
              class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl hover:bg-white/5 transition-colors text-left group">
              <!-- Avatar -->
              <div class="w-8 h-8 rounded-lg flex items-center justify-center text-white text-xs font-bold flex-shrink-0 shadow-lg"
                :style="{background:`hsl(${avatarHue},65%,55%)`}">
                {{ avatarLetter }}
              </div>
              <div class="flex-1 min-w-0">
                <p class="text-white/85 text-sm font-medium truncate leading-tight">{{ auth.displayName }}</p>
                <p class="text-white/30 text-xs truncate leading-tight mt-0.5">
                  {{ auth.isAdmin ? '⚡ 管理员' : auth.username }}
                </p>
              </div>
              <ChevronDown :class="['w-4 h-4 text-white/25 transition-transform flex-shrink-0', userMenuOpen ? 'rotate-180' : '']" />
            </button>

            <Transition name="menu-up">
              <div v-if="userMenuOpen"
                class="absolute bottom-full left-0 right-0 mb-2 bg-panel border border-white/10 rounded-xl p-1.5 shadow-2xl"
                style="box-shadow: 0 -8px 32px rgba(0,0,0,0.5), 0 0 0 1px rgba(255,255,255,0.06);">
                <div class="px-3.5 py-2.5 mb-1">
                  <p class="text-white/30 text-xs font-medium">{{ auth.isAdmin ? '⚡ 管理员权限' : '普通用户' }}</p>
                </div>
                <button @click="profileOpen=true; userMenuOpen=false"
                  class="w-full flex items-center gap-2.5 px-3.5 py-2.5 rounded-lg text-sm text-white/60 hover:bg-white/5 transition-colors font-medium">
                  <Settings class="w-4 h-4" />个人设置
                </button>
                <button @click="handleLogout"
                  class="w-full flex items-center gap-2.5 px-3.5 py-2.5 rounded-lg text-sm text-rose-400 hover:bg-rose-500/10 transition-colors font-medium">
                  <LogOut class="w-4 h-4" />退出登录
                </button>
              </div>
            </Transition>
          </div>
        </template>
        <template v-else>
          <router-link to="/login"
            class="flex items-center justify-center gap-2 w-full py-3 rounded-xl text-sm font-semibold transition-all"
            style="background: linear-gradient(135deg, #0077aa 0%, #00d4ff 100%); color: #070b14;">
            <User class="w-4 h-4" />登录
          </router-link>
        </template>
      </div>
    </aside>

    <!-- ══ Main ════════════════════════════════════════════════════ -->
    <div class="lg:pl-[260px] flex-1 flex flex-col min-w-0">

      <!-- Mobile topbar -->
      <header class="h-16 bg-surface border-b border-white/5 flex items-center gap-3.5 px-5 lg:hidden sticky top-0 z-10">
        <button class="p-2 rounded-lg text-white/30 hover:text-white/70 hover:bg-white/5 transition-colors" @click="sidebarOpen=true">
          <Menu class="w-5 h-5" />
        </button>
        <div class="flex items-center gap-2">
          <CopilotHubLogo cls="h-6" sty="color:#ffffff;" />
          <span class="font-semibold text-white/80 text-base tracking-wide">Copilot Hub</span>
        </div>
        <div v-if="auth.isLoggedIn" class="ml-auto">
          <div class="w-8 h-8 rounded-lg flex items-center justify-center text-white text-xs font-bold"
            :style="{background:`hsl(${avatarHue},65%,55%)`}">
            {{ avatarLetter }}
          </div>
        </div>
      </header>

      <!-- Content -->
      <main class="flex-1 bg-grid">
        <div class="p-6 sm:p-8 lg:p-10 max-w-[1440px] mx-auto w-full">
          <router-view />
        </div>
      </main>
    </div>

    </template><!-- end app shell -->

    <!-- These teleport to <body>, position here doesn't matter -->
    <ToastContainer />
    <ConfirmDialog ref="confirmDialogInst" />
    <UserProfileModal v-model="profileOpen" />
  </div>
</template>

<style scoped>
.overlay-enter-active, .overlay-leave-active { transition: opacity 0.2s; }
.overlay-enter-from, .overlay-leave-to { opacity: 0; }

.menu-up-enter-active, .menu-up-leave-active { transition: all 0.15s cubic-bezier(0.4,0,0.2,1); }
.menu-up-enter-from, .menu-up-leave-to { opacity: 0; transform: translateY(4px); }

.bg-void { background-color: var(--color-void); }
.bg-surface { background-color: var(--color-surface); }
.bg-panel { background-color: var(--color-panel); }
.text-neon { color: var(--color-neon); }
</style>
