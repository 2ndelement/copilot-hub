<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { Search, ChevronLeft, ChevronRight, Cpu, Globe,
         AlertCircle, CheckCircle, Clock, ArrowUpDown, Filter, X } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth.js'
import * as api from '@/api/index.js'
import dayjs from 'dayjs'

const auth = useAuthStore()

// ── Filters ───────────────────────────────────────────────────────────────────
const filterUsername = ref('')
const filterModel    = ref('')
const filterSource   = ref('')   // '' | 'copilot' | 'ext'
const filterDays     = ref(7)
const page           = ref(1)
const pageSize       = ref(50)

// ── Data ──────────────────────────────────────────────────────────────────────
const logs    = ref([])
const total   = ref(0)
const pages   = ref(1)
const loading = ref(false)
const error   = ref(null)

// ── All users list (admin only) ───────────────────────────────────────────────
const allUsers = ref([])
const userSearch = ref('')
const filteredUsers = computed(() =>
  allUsers.value.filter(u =>
    !userSearch.value ||
    u.username.toLowerCase().includes(userSearch.value.toLowerCase()) ||
    (u.display_name || '').toLowerCase().includes(userSearch.value.toLowerCase())
  )
)

async function loadUsers() {
  if (!auth.isAdmin) return
  try {
    const r = await api.adminListUsers()
    // admin endpoint returns plain array
    allUsers.value = Array.isArray(r.data) ? r.data : (r.data?.data || [])
  } catch {}
}

// ── Load logs ─────────────────────────────────────────────────────────────────
async function loadLogs() {
  loading.value = true
  error.value = null
  try {
    const params = {
      page: page.value,
      page_size: pageSize.value,
      days: filterDays.value,
    }
    if (auth.isAdmin && filterUsername.value) params.username = filterUsername.value
    if (filterModel.value.trim()) params.model = filterModel.value.trim()
    if (filterSource.value) params.source = filterSource.value
    const r = await api.getLogs(params)
    logs.value   = r.data.logs || []
    total.value  = r.data.total || 0
    pages.value  = r.data.pages || 1
  } catch (e) {
    error.value = e?.response?.data?.detail || e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

function resetPage() { page.value = 1; loadLogs() }
watch([filterUsername, filterModel, filterSource, filterDays, pageSize], resetPage)
watch(page, loadLogs)
onMounted(() => { loadLogs(); loadUsers() })

// ── Formatters ────────────────────────────────────────────────────────────────
function fmt(n) {
  if (!n) return '0'
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M'
  if (n >= 1_000)     return (n / 1_000).toFixed(1) + 'K'
  return String(n)
}
function fmtLatency(ms) {
  if (!ms) return '—'
  if (ms >= 60_000) return (ms / 60_000).toFixed(1) + 'm'
  if (ms >= 1_000)  return (ms / 1_000).toFixed(1) + 's'
  return ms + 'ms'
}
function fmtTime(ts) {
  if (!ts) return '—'
  const d = dayjs.unix(ts)
  const now = dayjs()
  if (now.diff(d, 'hours') < 24) return d.format('HH:mm:ss')
  return d.format('MM-DD HH:mm')
}
function statusColor(code) {
  if (!code) return 'rgba(255,255,255,0.25)'
  if (code < 300) return '#00e5a0'
  if (code < 400) return '#fbbf24'
  return '#fb7185'
}
function latencyColor(ms) {
  if (!ms) return 'rgba(255,255,255,0.2)'
  if (ms < 3000)  return '#00e5a0'
  if (ms < 15000) return '#fbbf24'
  return '#fb7185'
}
function modelShort(model) {
  if (!model) return '—'
  // Strip @provider suffix
  const base = model.split('@')[0]
  if (base.length <= 24) return base
  // Abbreviate long names
  return base.split('-').slice(-3).join('-')
}

// ── Avatar color ──────────────────────────────────────────────────────────────
function avatarHue(username) {
  let h = 0
  for (const c of (username || '')) h = (h * 31 + c.charCodeAt(0)) % 360
  return h
}
</script>

<template>
  <div class="space-y-4 animate-fade-in">

    <!-- Header -->
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-white tracking-tight">调用日志</h1>
        <p class="text-white/30 text-xs mt-0.5">近 {{ filterDays }} 天 · {{ total.toLocaleString() }} 条记录</p>
      </div>
    </div>

    <!-- ── Filter bar ────────────────────────────────────────────────────── -->
    <div class="rounded-xl p-3.5 flex flex-wrap gap-2.5 items-center"
      style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">

      <!-- Admin: user select -->
      <div v-if="auth.isAdmin" class="relative">
        <div class="flex items-center gap-1.5 px-3 py-2 rounded-lg cursor-pointer text-xs"
          style="background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);min-width:140px;"
          @click="$refs.userDropdown.classList.toggle('hidden')">
          <div v-if="filterUsername"
            class="w-4 h-4 rounded-full flex items-center justify-center text-[9px] font-bold flex-shrink-0"
            :style="`background:hsl(${avatarHue(filterUsername)},55%,35%);color:#fff;`">
            {{ (filterUsername[0]||'?').toUpperCase() }}
          </div>
          <span :class="filterUsername ? 'text-white' : 'text-white/40'">
            {{ filterUsername || '所有用户' }}
          </span>
          <X v-if="filterUsername" class="w-3 h-3 ml-auto text-white/30 hover:text-white/70"
            @click.stop="filterUsername=''" />
        </div>
        <div ref="userDropdown" class="hidden absolute top-full left-0 mt-1 z-30 rounded-xl overflow-hidden w-52"
          style="background:#0f1929;border:1px solid rgba(255,255,255,0.1);box-shadow:0 8px 32px rgba(0,0,0,0.5);">
          <div class="p-2">
            <input v-model="userSearch" placeholder="搜索用户…"
              class="w-full px-2 py-1.5 rounded-lg text-xs outline-none"
              style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.08);color:#fff;"
              @click.stop />
          </div>
          <div class="max-h-52 overflow-y-auto">
            <div class="px-3 py-2 text-xs text-white/30 cursor-pointer hover:bg-white/5 transition-colors"
              @click="filterUsername='';$refs.userDropdown.classList.add('hidden')">所有用户</div>
            <div v-for="u in filteredUsers" :key="u.username"
              class="flex items-center gap-2 px-3 py-2 text-xs cursor-pointer hover:bg-white/5 transition-colors"
              @click="filterUsername=u.username;$refs.userDropdown.classList.add('hidden');userSearch=''">
              <div class="w-5 h-5 rounded-full flex items-center justify-center text-[9px] font-bold flex-shrink-0"
                :style="`background:hsl(${avatarHue(u.username)},55%,35%);color:#fff;`">
                {{ (u.username[0]||'?').toUpperCase() }}
              </div>
              <span class="text-white/70 truncate">{{ u.display_name || u.username }}</span>
              <span v-if="u.display_name && u.display_name!==u.username"
                class="text-white/25 text-[10px] truncate">{{ u.username }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Model filter -->
      <div class="relative flex items-center">
        <Search class="absolute left-2.5 w-3 h-3 text-white/25 pointer-events-none" />
        <input v-model="filterModel" placeholder="模型名过滤…"
          class="pl-7 pr-3 py-2 rounded-lg text-xs outline-none transition-all"
          style="background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);color:#fff;width:160px;"
          @focus="$event.target.style.borderColor='rgba(0,212,255,0.3)'"
          @blur="$event.target.style.borderColor='rgba(255,255,255,0.08)'" />
        <X v-if="filterModel" class="absolute right-2 w-3 h-3 text-white/30 hover:text-white/70 cursor-pointer"
          @click="filterModel=''" />
      </div>

      <!-- Source filter -->
      <div class="flex rounded-lg overflow-hidden" style="border:1px solid rgba(255,255,255,0.08);">
        <button v-for="opt in [{v:'',l:'全部'},{v:'copilot',l:'Copilot'},{v:'ext',l:'第三方'}]" :key="opt.v"
          @click="filterSource=opt.v"
          class="px-3 py-2 text-xs transition-all"
          :style="filterSource===opt.v
            ? 'background:rgba(0,212,255,0.12);color:#00d4ff;'
            : 'background:rgba(255,255,255,0.03);color:rgba(255,255,255,0.35);'">
          {{ opt.l }}
        </button>
      </div>

      <!-- Days selector -->
      <div class="flex rounded-lg overflow-hidden" style="border:1px solid rgba(255,255,255,0.08);">
        <button v-for="d in [1,3,7,14,30]" :key="d" @click="filterDays=d"
          class="px-2.5 py-2 text-xs transition-all"
          :style="filterDays===d
            ? 'background:rgba(167,139,250,0.12);color:#a78bfa;'
            : 'background:rgba(255,255,255,0.03);color:rgba(255,255,255,0.35);'">
          {{ d }}天
        </button>
      </div>

      <!-- Page size -->
      <select v-model="pageSize"
        class="px-2.5 py-2 rounded-lg text-xs outline-none ml-auto"
        style="background:#0f1a2e;border:1px solid rgba(255,255,255,0.08);color:rgba(255,255,255,0.55);">
        <option value="20" style="background:#0f1a2e;color:rgba(255,255,255,0.75);">20条/页</option>
        <option value="50" style="background:#0f1a2e;color:rgba(255,255,255,0.75);">50条/页</option>
        <option value="100" style="background:#0f1a2e;color:rgba(255,255,255,0.75);">100条/页</option>
      </select>
    </div>

    <!-- ── Error ─────────────────────────────────────────────────────────── -->
    <div v-if="error"
      class="rounded-xl p-3.5 flex items-center gap-3 text-sm"
      style="background:rgba(251,113,133,0.07);border:1px solid rgba(251,113,133,0.2);color:#fb7185;">
      <AlertCircle class="w-4 h-4 flex-shrink-0" />{{ error }}
    </div>

    <!-- ── Table ─────────────────────────────────────────────────────────── -->
    <div class="rounded-xl overflow-hidden"
      style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">

      <!-- Loading overlay -->
      <div v-if="loading && !logs.length" class="py-24 flex items-center justify-center gap-3">
        <div class="w-4 h-4 rounded-full border-2 border-[#00d4ff] border-t-transparent animate-spin" />
        <span class="text-sm text-white/30">加载中…</span>
      </div>

      <div v-else>
        <!-- Table header -->
        <div class="grid text-[10px] font-semibold uppercase tracking-widest text-white/25 px-4 py-2.5 border-b"
          style="border-color:rgba(255,255,255,0.05);"
          :class="auth.isAdmin ? 'grid-cols-[1fr_1.8fr_0.8fr_0.9fr_0.7fr_0.6fr_0.6fr]' : 'grid-cols-[2fr_0.9fr_0.9fr_0.7fr_0.6fr_0.6fr]'">
          <div v-if="auth.isAdmin">用户</div>
          <div>模型</div>
          <div>来源</div>
          <div class="text-right">Tokens</div>
          <div class="text-right">状态</div>
          <div class="text-right">耗时</div>
          <div class="text-right">时间</div>
        </div>

        <!-- Rows -->
        <div v-if="logs.length" class="divide-y divide-white/[0.03]">
          <div v-for="log in logs" :key="`${log.source}-${log.id}`"
            class="grid items-center px-4 py-2.5 hover:bg-white/[0.018] transition-colors group text-xs"
            :class="auth.isAdmin ? 'grid-cols-[1fr_1.8fr_0.8fr_0.9fr_0.7fr_0.6fr_0.6fr]' : 'grid-cols-[2fr_0.9fr_0.9fr_0.7fr_0.6fr_0.6fr]'">

            <!-- User (admin only) -->
            <div v-if="auth.isAdmin" class="flex items-center gap-2 min-w-0">
              <div class="w-5 h-5 rounded-full flex items-center justify-center text-[9px] font-bold flex-shrink-0"
                :style="`background:hsl(${avatarHue(log.username)},55%,28%);color:#fff;border:1px solid hsl(${avatarHue(log.username)},55%,40%)`">
                {{ (log.username[0]||'?').toUpperCase() }}
              </div>
              <span class="truncate text-white/60">{{ log.display_name }}</span>
            </div>

            <!-- Model -->
            <div class="flex items-center gap-1.5 min-w-0">
              <component :is="log.source==='copilot' ? Cpu : Globe"
                class="w-3 h-3 flex-shrink-0"
                :style="log.source==='copilot' ? 'color:#00d4ff44;' : 'color:#a78bfa44;'" />
              <span class="font-mono truncate" :style="log.source==='copilot' ? 'color:rgba(255,255,255,0.65)' : 'color:rgba(255,255,255,0.6)'">
                {{ modelShort(log.model) }}
              </span>
            </div>

            <!-- Source -->
            <div>
              <span class="text-[10px] px-1.5 py-0.5 rounded-full"
                :style="log.source==='copilot'
                  ? 'background:rgba(0,212,255,0.07);color:rgba(0,212,255,0.6);border:1px solid rgba(0,212,255,0.12);'
                  : 'background:rgba(167,139,250,0.07);color:rgba(167,139,250,0.6);border:1px solid rgba(167,139,250,0.12);'">
                {{ log.source === 'copilot'
                    ? ('Copilot' + (log.provider_name ? ': ' + log.provider_name : ''))
                    : (log.provider_name || '第三方') }}
              </span>
            </div>

            <!-- Tokens -->
            <div class="text-right">
              <span class="font-mono tabular-nums text-white/55">{{ fmt(log.total_tokens) }}</span>
              <div class="text-[10px] text-white/20 mt-0.5">
                ↑{{ fmt(log.prompt_tokens) }} ↓{{ fmt(log.completion_tokens) }}
              </div>
            </div>

            <!-- Status -->
            <div class="text-right">
              <span class="font-mono tabular-nums" :style="{color: statusColor(log.status_code)}">
                {{ log.status_code || '—' }}
              </span>
            </div>

            <!-- Latency -->
            <div class="text-right">
              <span class="font-mono tabular-nums" :style="{color: latencyColor(log.latency_ms)}">
                {{ fmtLatency(log.latency_ms) }}
              </span>
            </div>

            <!-- Time -->
            <div class="text-right">
              <span class="text-white/25 font-mono tabular-nums text-[11px]">{{ fmtTime(log.created_at) }}</span>
            </div>
          </div>
        </div>

        <!-- Empty -->
        <div v-else-if="!loading" class="py-16 text-center text-white/25 text-sm">
          暂无调用记录
        </div>
      </div>
    </div>

    <!-- ── Pagination ─────────────────────────────────────────────────────── -->
    <div v-if="pages > 1" class="flex items-center justify-between">
      <span class="text-xs text-white/25">
        第 {{ page }} / {{ pages }} 页 · 共 {{ total.toLocaleString() }} 条
      </span>
      <div class="flex items-center gap-1">
        <button @click="page = Math.max(1, page-1)" :disabled="page<=1"
          class="flex items-center gap-1 px-3 py-2 rounded-lg text-xs transition-all"
          :class="page<=1 ? 'opacity-30 pointer-events-none' : 'hover:bg-white/5'"
          style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.07);color:rgba(255,255,255,0.5);">
          <ChevronLeft class="w-3 h-3" />上一页
        </button>

        <!-- Page numbers -->
        <template v-for="p in pages" :key="p">
          <button v-if="Math.abs(p - page) <= 2 || p === 1 || p === pages"
            @click="page = p"
            class="w-8 h-8 rounded-lg text-xs font-medium transition-all"
            :style="p === page
              ? 'background:rgba(0,212,255,0.15);color:#00d4ff;border:1px solid rgba(0,212,255,0.3);'
              : 'background:rgba(255,255,255,0.03);color:rgba(255,255,255,0.35);border:1px solid rgba(255,255,255,0.07);'">
            {{ p }}
          </button>
          <span v-else-if="p === page-3 || p === page+3" class="text-white/20 text-xs px-1">…</span>
        </template>

        <button @click="page = Math.min(pages, page+1)" :disabled="page>=pages"
          class="flex items-center gap-1 px-3 py-2 rounded-lg text-xs transition-all"
          :class="page>=pages ? 'opacity-30 pointer-events-none' : 'hover:bg-white/5'"
          style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.07);color:rgba(255,255,255,0.5);">
          下一页<ChevronRight class="w-3 h-3" />
        </button>
      </div>
    </div>

  </div>
</template>
