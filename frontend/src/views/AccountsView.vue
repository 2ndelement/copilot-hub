<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { RefreshCw, Plus, Trash2, CheckCircle2, AlertCircle, Clock, Zap, Eye, EyeOff, Power, PowerOff } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import { useToast } from '@/composables/useToast.js'
import { useConfirm } from '@/composables/useConfirm.js'
import { useAuthStore } from '@/stores/auth.js'
import { useAccountsStore } from '@/stores/accounts.js'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const accountsStore = useAccountsStore()

// Store exposes: accounts, loading, refresh(), invalidate()
const accounts = accountsStore.accounts  // reactive ref from store
const { success, error: toastError } = useToast()
const { confirm } = useConfirm()
const togglingId = ref(null)  // tracks which account is being toggled
const deletingId = ref(null)
const filterOwn = ref(false)
const filterActive = ref(false)

// Optimistic toggle with splice (guarantees Vue reactivity)
async function toggleAccount(id) {
  const idx = accounts.findIndex(a => a.account_id === id)
  if (idx === -1) return
  const acct = accounts[idx]
  const wasActive = acct.status !== 'inactive'
  // Splice-replace the object to force Vue to see the change
  accounts.splice(idx, 1, {
    ...acct,
    status: wasActive ? 'inactive' : 'active',
    in_pool: !wasActive,
  })
  togglingId.value = id
  try {
    if (wasActive) {
      await api.deleteGithubAccount(id)
      success('账号已停用')
    } else {
      await api.enableGithubAccount(id)
      success('账号已启用')
    }
    // Trigger background refresh to sync with server
    accountsStore.invalidate()
  } catch (e) {
    // Revert
    accounts.splice(idx, 1, acct)
    toastError(e?.response?.data?.detail || '操作失败')
  } finally { togglingId.value = null }
}

async function permanentDeleteAccount(id) {
  if (!await confirm('将永久删除该账号记录，无法恢复。确定？', { title: '永久删除账号', okText: '确认删除', type: 'danger' })) return
  deletingId.value = id
  try {
    await api.permanentDeleteGithubAccount(id)
    accounts.splice(accounts.findIndex(a => a.account_id === id), 1)
    accountsStore.invalidate()
    success('账号已删除')
  }
  catch (e) { toastError(e?.response?.data?.detail || '操作失败') }
  finally { deletingId.value = null }
}
const filteredAccounts = computed(() => {
  return accounts.filter(a => {
    if (filterOwn.value && a.owner_user_id !== auth.userId) return false
    if (filterActive.value && a.status !== 'active') return false
    return true
  })
})

onMounted(() => {
  // If navigated from AddAccountView with ?fresh=1, trigger a refresh
  if (route.query.fresh === '1') {
    accountsStore.invalidate()
    router.replace({ path: '/accounts' })  // clean up URL
  }
})

const QUOTA_LABELS = { premium_interactions:'高级交互', chat_premium:'高级对话', chat:'普通对话', completions:'代码补全', copilotEditsCodeReview:'代码审查' }

// SKU display config: label + color style
const SKU_LABELS = {
  free_educational_quota: { text: 'Education', style: 'background:rgba(99,102,241,0.12); color:#818cf8; border:1px solid rgba(99,102,241,0.25);' },
  free_limited_copilot:   { text: 'Free',      style: 'background:rgba(251,191,36,0.12); color:#fbbf24; border:1px solid rgba(251,191,36,0.2);' },
  copilot_pro:            { text: 'Pro',       style: 'background:rgba(0,212,255,0.1);   color:#00d4ff; border:1px solid rgba(0,212,255,0.2);' },
  copilot_pro_plus:       { text: 'Pro+',      style: 'background:rgba(139,92,246,0.12); color:#a78bfa; border:1px solid rgba(139,92,246,0.25);' },
}

function statusConfig(status) {
  const map = {
    active:       { icon: CheckCircle2, cls: 'badge-active',   label: '活跃', dot: '#00e5a0', pulse: true },
    error:        { icon: AlertCircle,  cls: 'badge-error',    label: '错误', dot: '#fb7185', pulse: false },
    rate_limited: { icon: Clock,        cls: 'badge-limited',  label: '限速', dot: '#fbbf24', pulse: false },
    inactive:     { icon: EyeOff,       cls: 'badge-inactive', label: '停用', dot: '#475569', pulse: false },
  }
  return map[status] || { icon: Clock, cls: 'badge-inactive', label: status, dot: '#475569', pulse: false }
}

function barClass(pct) {
  if (pct === undefined || pct === null) return 'bg-white/10'
  if (pct > 50) return 'bar-green'
  if (pct > 20) return 'bar-amber'
  return 'bar-red'
}

function quotaColor(pct) {
  if (pct === undefined || pct === null) return '#475569'
  if (pct > 50) return '#00e5a0'
  if (pct > 20) return '#fbbf24'
  return '#fb7185'
}

onMounted(() => { /* providers moved to /quota */ })
</script>

<template>
  <div class="space-y-6 animate-fade-in">
    <!-- Header -->
    <div class="flex items-center justify-between flex-wrap gap-3">
      <div>
        <h1 class="text-2xl lg:text-3xl font-bold text-white tracking-tight">Copilot 账号</h1>
        <p class="text-white/30 text-sm mt-1">已添加的 GitHub Copilot 账号及实时配额</p>
      </div>
      <div class="flex gap-3 flex-wrap">
        <!-- Filter toggles -->
        <button @click="filterOwn = !filterOwn"
          class="flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium transition-all"
          :style="filterOwn
            ? 'background:rgba(0,212,255,0.12); border:1px solid rgba(0,212,255,0.3); color:#00d4ff;'
            : 'background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);'">
          我的账号
        </button>
        <button @click="filterActive = !filterActive"
          class="flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium transition-all"
          :style="filterActive
            ? 'background:rgba(0,229,160,0.1); border:1px solid rgba(0,229,160,0.3); color:#00e5a0;'
            : 'background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);'">
          仅启用
        </button>
        <button @click="accountsStore.refresh()"
          class="flex items-center gap-2.5 px-5 py-2.5 rounded-xl text-sm font-medium transition-all"
          style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.5);"
          :class="{'opacity-40 pointer-events-none':accountsStore.loading}">
          <RefreshCw class="w-4 h-4" :class="{'animate-spin':accountsStore.loading}" />刷新
        </button>
        <button @click="router.push('/add-account')"
          class="flex items-center gap-2.5 px-5 py-2.5 rounded-xl text-sm font-bold transition-all"
          style="background:linear-gradient(135deg, #0077aa, #00d4ff); color:#070b14;">
          <Plus class="w-4 h-4" />添加账号
        </button>
      </div>
    </div>

    <!-- Loading skeleton -->
    <div v-if="accountsStore.loading && !accounts.length" class="grid gap-5 lg:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
      <div v-for="i in 4" :key="i" class="rounded-2xl p-6 flex flex-col gap-4 animate-pulse"
        style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
        <!-- header -->
        <div class="flex items-center justify-between gap-3">
          <div class="flex items-center gap-3.5">
            <div class="w-12 h-12 rounded-xl bg-white/[0.06] flex-shrink-0"></div>
            <div class="space-y-2">
              <div class="h-3.5 w-24 rounded-full bg-white/[0.07]"></div>
              <div class="h-2.5 w-16 rounded-full bg-white/[0.04]"></div>
            </div>
          </div>
          <div class="h-7 w-14 rounded-full bg-white/[0.06]"></div>
        </div>
        <!-- quota bars -->
        <div class="space-y-2.5">
          <div v-for="j in 3" :key="j" class="space-y-1.5">
            <div class="flex justify-between">
              <div class="h-2 w-20 rounded-full bg-white/[0.05]"></div>
              <div class="h-2 w-12 rounded-full bg-white/[0.05]"></div>
            </div>
            <div class="h-1.5 rounded-full bg-white/[0.04]">
              <div class="h-full rounded-full bg-white/[0.08]" :style="`width:${[65,40,80][j-1]}%`"></div>
            </div>
          </div>
        </div>
        <!-- footer -->
        <div class="flex justify-between mt-auto pt-1">
          <div class="h-2.5 w-28 rounded-full bg-white/[0.04]"></div>
          <div class="h-7 w-16 rounded-full bg-white/[0.06]"></div>
        </div>
      </div>
    </div>

    <!-- Empty state -->
    <div v-else-if="!accounts.length"
      class="text-center py-24 rounded-2xl"
      style="background:rgba(15,24,41,0.5); border:2px dashed rgba(255,160,0,0.25);">
      <div class="w-16 h-16 rounded-2xl flex items-center justify-center mx-auto mb-5"
        style="background:rgba(255,160,0,0.1); border:1px solid rgba(255,160,0,0.2);">
        <Zap class="w-8 h-8" style="color:rgba(255,160,0,0.6);" />
      </div>
      <p class="font-semibold mb-2 text-base" style="color:#ffcc44;">还没有添加账号</p>
      <p class="text-sm mb-1" style="color:rgba(255,200,100,0.6);">添加你的 GitHub Copilot 账号以开始共享额度</p>
      <p class="text-xs mb-6 flex items-center justify-center gap-1.5" style="color:rgba(255,160,0,0.5);">
        <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg>
        <span>未添加账号时，你的 API Key 将被拒绝（403），无法使用任何接口</span>
      </p>
      <button @click="router.push('/add-account')"
        class="px-6 py-3 rounded-xl text-sm font-bold transition-all"
        style="background:linear-gradient(135deg, #ffaa00, #ff6600); color:#0a0a0a;">
        立即添加第一个账号 →
      </button>
    </div>

    <!-- No results after filter -->
    <div v-else-if="filteredAccounts.length === 0" class="text-center py-16 text-white/30 text-sm">
      没有符合条件的账号
    </div>

    <!-- Account grid -->
    <div v-else class="grid gap-5 lg:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
      <div v-for="(acct, i) in filteredAccounts" :key="acct.account_id"
        class="rounded-2xl p-6 flex flex-col gap-4 transition-all duration-300 animate-fade-in"
        :style="{
          background: acct.status === 'inactive' ? 'rgba(10,16,30,0.7)' : 'rgba(15,24,41,0.8)',
          border:'1px solid rgba(255,255,255,0.06)',
          opacity: acct.status === 'inactive' ? '0.65' : '1',
          animationDelay: `${i*50}ms`,
        }"
        @mouseover="$event.currentTarget.style.borderColor='rgba(255,255,255,0.1)'"
        @mouseout="$event.currentTarget.style.borderColor='rgba(255,255,255,0.06)'">

        <!-- Account header -->
        <div class="flex items-center justify-between gap-3">
          <div class="flex items-center gap-3.5">
            <div class="relative flex-shrink-0">
              <img :src="`/avatar/${acct.github_login}`"
                class="w-12 h-12 rounded-xl object-cover" style="background:rgba(255,255,255,0.05);" />
              <!-- Status dot -->
              <span class="absolute -bottom-1 -right-1 w-4 h-4 rounded-full border-2 flex-shrink-0"
                style="border-color:#0f1829;"
                :style="{background: statusConfig(acct.status).dot}"
                :class="statusConfig(acct.status).pulse ? 'dot-pulse' : ''" />
            </div>
            <div>
              <p class="font-semibold text-base text-white leading-tight">{{ acct.github_login }}</p>
              <p class="text-xs text-white/30 mt-0.5 truncate">
                <span v-if="SKU_LABELS[acct.access_type_sku]"
                  class="inline-block mr-1 px-1.5 py-0.5 rounded text-[10px] font-semibold"
                  :style="SKU_LABELS[acct.access_type_sku].style">
                  {{ SKU_LABELS[acct.access_type_sku].text }}
                </span>
                {{ acct.copilot_plan || acct.account_type || '—' }}
              </p>
              <p v-if="acct.owner_display_name" class="text-xs mt-1 flex items-center gap-1" style="color:rgba(0,229,160,0.55);">
                <span style="font-size:10px;">👤</span>{{ acct.owner_display_name }}
              </p>
            </div>
          </div>
          <span :class="['text-xs px-2.5 py-1.5 rounded-lg font-semibold flex-shrink-0', statusConfig(acct.status).cls]">
            {{ statusConfig(acct.status).label }}
          </span>
        </div>

        <!-- Error -->
        <div v-if="acct.error"
          class="text-sm rounded-xl px-4 py-3"
          style="background:rgba(251,113,133,0.08); border:1px solid rgba(251,113,133,0.15); color:#fb7185;">
          {{ acct.error }}
        </div>

        <!-- Quota bars -->
        <div v-else-if="acct.quota && Object.keys(acct.quota).length" class="space-y-3.5">
          <div v-for="(q, name) in acct.quota" :key="name" class="space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-xs text-white/40 font-medium">{{ QUOTA_LABELS[name] || name }}</span>
              <span v-if="q.unlimited" class="text-xs font-semibold" style="color:#00d4ff;">∞ 无限</span>
              <span v-else class="text-xs font-bold stat-number" :style="{color: quotaColor(q.percent_remaining)}">
                {{ q.remaining ?? '?' }} / {{ q.entitlement ?? '?' }}
              </span>
            </div>
            <div v-if="!q.unlimited" class="h-1.5 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.06);">
              <div class="h-full rounded-full transition-all duration-700" :class="barClass(q.percent_remaining)"
                :style="{width: (q.percent_remaining ?? 0) + '%'}" />
            </div>
          </div>
        </div>

        <!-- Footer -->
        <div class="flex items-center justify-between pt-3.5 mt-auto" style="border-top:1px solid rgba(255,255,255,0.05);">
          <div class="flex items-center gap-2.5">
            <span v-if="acct.in_pool"
              class="text-xs px-2.5 py-1 rounded-full font-semibold"
              style="background:rgba(0,229,160,0.1); color:#00e5a0; border:1px solid rgba(0,229,160,0.2);">
              ✓ 池中
            </span>
            <span v-else class="text-xs px-2 py-0.5 rounded-full" style="color:#475569;">未入池</span>
            <span v-if="acct.quota_reset_date" class="text-xs text-white/20">↻ {{ acct.quota_reset_date }}</span>
          </div>

          <!-- Action buttons: same position, switch by status -->
          <div v-if="auth.isAdmin || acct.owner_user_id === auth.userId" class="flex items-center gap-1">
            <!-- Toggle: PowerOff (active→停用) | Power (inactive→启用) -->
            <button @click="toggleAccount(acct.account_id)"
              class="toggle-btn"
              :class="[
                togglingId === acct.account_id ? 'toggling' : '',
                acct.status === 'inactive' ? 'toggle-enable' : 'toggle-disable',
              ]"
              :title="acct.status === 'inactive' ? '重新启用' : '停用账号'"
              :disabled="togglingId === acct.account_id">
              <span v-if="togglingId === acct.account_id" class="spin-ring"></span>
              <Power v-else-if="acct.status === 'inactive'" class="w-4 h-4" />
              <PowerOff v-else class="w-4 h-4" />
            </button>

            <!-- Permanent delete: only for inactive -->
            <button v-if="acct.status === 'inactive'" @click="permanentDeleteAccount(acct.account_id)"
              class="del-btn"
              :class="{'opacity-30 pointer-events-none': deletingId === acct.account_id}"
              title="永久删除">
              <Trash2 class="w-4 h-4" />
            </button>
          </div>
        </div>

      </div>
    </div>

  </div>
</template>

<style scoped>
/* Toggle button base */
.toggle-btn {
  position: relative;
  display: flex; align-items: center; justify-content: center;
  width: 2.25rem; height: 2.25rem;
  border-radius: 0.625rem;
  color: rgba(255,255,255,0.25);
  transition: color 0.15s, background 0.15s, transform 0.12s;
  cursor: pointer;
}
.toggle-btn:not(:disabled):hover { transform: scale(1.1); }
.toggle-btn:not(:disabled):active { transform: scale(0.92); }
.toggle-btn:disabled { opacity: 0.4; cursor: default; }

/* Disable style */
.toggle-disable:not(:disabled):hover {
  color: #fbbf24;
  background: rgba(251,191,36,0.12);
}
/* Enable style */
.toggle-enable:not(:disabled):hover {
  color: #00e5a0;
  background: rgba(0,229,160,0.12);
}
/* Loading state */
.toggle-btn.toggling { color: rgba(255,255,255,0.15); }

/* Spinning ring */
.spin-ring {
  width: 1rem; height: 1rem;
  border-radius: 50%;
  border: 2px solid rgba(255,255,255,0.15);
  border-top-color: rgba(255,255,255,0.5);
  animation: spin 0.7s linear infinite;
  display: inline-block;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* Delete button */
.del-btn {
  display: flex; align-items: center; justify-content: center;
  width: 2.25rem; height: 2.25rem;
  border-radius: 0.625rem;
  color: rgba(255,255,255,0.15);
  transition: color 0.15s, background 0.15s, transform 0.12s;
  cursor: pointer;
}
.del-btn:hover {
  color: #fb7185;
  background: rgba(251,113,133,0.12);
  transform: scale(1.1);
}
.del-btn:active { transform: scale(0.92); }
</style>
