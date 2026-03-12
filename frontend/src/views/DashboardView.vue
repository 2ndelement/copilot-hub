<script setup>
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { Cpu, Users, TrendingUp, AlertTriangle, UserPlus, Globe,
         ChevronDown, ChevronRight, Wifi, WifiOff, Zap, Database } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import dayjs from 'dayjs'

// ── State ─────────────────────────────────────────────────────────────────────
const loading = ref(true)
const summary = ref(null)
const trends = ref([])           // 14-day daily (still used for stats row)
const hourly48h = ref([])        // NEW: 48-slot hourly for trend chart
const usersUsage = ref([])
const acctLocalUsage = ref([])
const providersUsage = ref([])
const usersExtUsage = ref([])
const usersModelBreakdown = ref({})
const copilotModelUsage = ref([])
const providersModelUsage = ref([])
const acctModelBreakdown = ref({})
const hourlyToday = ref(Array.from({ length: 24 }, (_, h) => ({ hour: h, tokens: 0, requests: 0 })))
const activeTab = ref('trends')
const hasGithubAccount = ref(true)
const expandedUsers = ref(new Set())
const expandedAccounts = ref(new Set())
const wsConnected = ref(false)
const hoveredTrend = ref(null)
const accountsUsage   = ref([])

// ── Animated summary values ───────────────────────────────────────────────────
const animTodayTokens = ref(0)
const animTodayRequests = ref(0)
const animPoolActive = ref(0)
const animPoolLimited = ref(0)
const animPoolError = ref(0)
const animUsers = ref(0)

function animateTo(setter, target, duration = 700) {
  const start = setter.value
  if (start === target) return
  const diff = target - start
  const t0 = performance.now()
  const step = now => {
    const p = Math.min((now - t0) / duration, 1)
    setter.value = Math.round(start + diff * (1 - Math.pow(1 - p, 3)))
    if (p < 1) requestAnimationFrame(step)
    else setter.value = target
  }
  requestAnimationFrame(step)
}

function applySummary(s) {
  summary.value = s
  animateTo(animTodayTokens, s.today_tokens)
  animateTo(animTodayRequests, s.today_requests)
  animateTo(animPoolActive, s.pool?.active ?? 0)
  animateTo(animPoolLimited, s.pool?.rate_limited ?? 0)
  animateTo(animPoolError, s.pool?.error ?? 0)
  animateTo(animUsers, s.total_users)
}

// ── WebSocket ─────────────────────────────────────────────────────────────────
let ws = null, wsRetryTimer = null, wsRetries = 0

function connectWs() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  ws = new WebSocket(`${proto}://${location.host}/dashboard/live`)
  ws.onopen = () => { wsConnected.value = true; wsRetries = 0 }
  ws.onmessage = e => {
    try { const m = JSON.parse(e.data); if (m.type === 'summary') applySummary(m.data) } catch {}
  }
  ws.onclose = () => {
    wsConnected.value = false
    wsRetryTimer = setTimeout(connectWs, Math.min(2000 * Math.pow(1.5, wsRetries++), 30000))
  }
  ws.onerror = () => ws.close()
}

// ── Periodic refresh ──────────────────────────────────────────────────────────
let hourlyTimer = null
async function refreshHourly() {
  try {
    const [rToday, r48] = await Promise.all([api.getHourlyToday(), api.getHourly48h()])
    const base = Array.from({ length: 24 }, (_, h) => ({ hour: h, tokens: 0, requests: 0 }))
    const todayItems = Array.isArray(rToday.data) ? rToday.data : (rToday.data?.data || [])
    for (const d of todayItems) base[d.hour] = d
    hourlyToday.value = base
    hourly48h.value = Array.isArray(r48.data) ? r48.data : (r48.data?.data || [])
  } catch {}
}

// ── Initial load ──────────────────────────────────────────────────────────────
async function loadAll() {
  loading.value = true
  try {
    const [s, t, u, a, acSt, pu, eu, mb, cmu, amb, pmu, au] = await Promise.all([
      api.getSummary(), api.getDailyTrends(14), api.getUsersUsage(30),
      api.getAccountsLocalUsage(30), api.getAccountStatus(),
      api.getProvidersUsage(30), api.getUsersExtUsage(30),
      api.getUsersModelBreakdown(30), api.getCopilotModelUsage(30),
      api.getAccountsModelBreakdown(30), api.getProvidersModelUsage(30),
      api.getAccountsUsage(),
    ])
    applySummary(s.data)
    trends.value = t.data
    usersUsage.value = u.data
    acctLocalUsage.value = a.data
    hasGithubAccount.value = acSt.data.has_github_account
    providersUsage.value = pu.data
    usersExtUsage.value = eu.data
    usersModelBreakdown.value = mb.data || {}
    copilotModelUsage.value = cmu.data || []
    providersModelUsage.value = pmu.data || []
    acctModelBreakdown.value = amb.data || {}
    accountsUsage.value = Array.isArray(au.data) ? au.data : []
    await refreshHourly()
  } catch (e) { console.error(e) } finally { loading.value = false }
}

onMounted(() => { loadAll(); connectWs(); hourlyTimer = setInterval(refreshHourly, 60_000) })
onUnmounted(() => { clearTimeout(wsRetryTimer); clearInterval(hourlyTimer); ws?.close() })

// ── Computed ──────────────────────────────────────────────────────────────────
const mergedUsersUsage = computed(() => {
  const map = {}
  for (const u of usersUsage.value)
    map[u.username] = { username: u.username, display_name: u.display_name || u.username,
      copilot_requests: u.total_requests, copilot_tokens: u.total_tokens,
      ext_requests: 0, ext_tokens: 0, last_request_at: u.last_request_at }
  for (const u of usersExtUsage.value) {
    if (!map[u.username]) map[u.username] = { username: u.username, display_name: u.display_name || u.username,
      copilot_requests: 0, copilot_tokens: 0, ext_requests: 0, ext_tokens: 0, last_request_at: 0 }
    else if (u.display_name) map[u.username].display_name = u.display_name
    map[u.username].ext_requests = u.total_requests
    map[u.username].ext_tokens = u.total_tokens
    map[u.username].last_request_at = Math.max(map[u.username].last_request_at || 0, u.last_request_at || 0)
  }
  return Object.values(map).sort((a, b) => (b.copilot_tokens + b.ext_tokens) - (a.copilot_tokens + a.ext_tokens))
})

const copilotTotalRequests = computed(() => copilotModelUsage.value.reduce((s, m) => s + m.requests, 0))
const copilotTotalTokens  = computed(() => copilotModelUsage.value.reduce((s, m) => s + m.tokens,   0))

// ── Chart palette & model donut ───────────────────────────────────────────────
const MODEL_COLORS = ['#00d4ff','#a78bfa','#00e5a0','#fbbf24','#fb923c','#fb7185','#38bdf8','#c084fc']

// 合并 Copilot + 第三方模型（标记来源）
const allModelUsage = computed(() => {
  const map = {}
  for (const m of copilotModelUsage.value) {
    const key = m.model
    map[key] = { model: key, tokens: m.tokens, requests: m.requests, source: 'copilot', provider_name: 'Copilot' }
  }
  for (const m of providersModelUsage.value) {
    const key = m.model
    if (map[key]) {
      map[key].tokens += m.tokens
      map[key].requests += m.requests
    } else {
      map[key] = { model: key, tokens: m.tokens, requests: m.requests, source: 'provider', provider_name: m.provider_name || '' }
    }
  }
  return Object.values(map).sort((a, b) => b.tokens - a.tokens)
})

const topModels = computed(() =>
  allModelUsage.value.slice(0, 6).map((m, i) => ({ ...m, color: MODEL_COLORS[i] }))
)

const hoveredDonut = ref(null)  // index of hovered segment

const donutSegments = computed(() => {
  const total = topModels.value.reduce((s, m) => s + m.tokens, 0)
  if (!total) return []
  const R = 30, C = 2 * Math.PI * R
  let cumDeg = -90
  return topModels.value.map(m => {
    const frac = m.tokens / total
    const seg = { ...m, frac, dash: C * frac, C, rotDeg: cumDeg }
    cumDeg += frac * 360
    return seg
  })
})

// ── Pool gauge ────────────────────────────────────────────────────────────────
const GAUGE_R = 38, GAUGE_C = 2 * Math.PI * GAUGE_R
const poolUtil = computed(() => {
  const p = summary.value?.pool
  return p?.total ? p.active / p.total : 0
})

// ── SVG area chart (uses hourly48h for trends tab) ────────────────────────────
function smoothPath(data, key, w = 560, h = 72, pad = 5) {
  if (!data.length) return { line: '', fill: '', pts: [] }
  const max = Math.max(...data.map(d => d[key]), 1)
  const pts = data.map((d, i) => ({
    x: (i / Math.max(data.length - 1, 1)) * w,
    y: h - pad - (d[key] / max) * (h - pad * 2),
  }))
  let line = `M${pts[0].x.toFixed(1)},${pts[0].y.toFixed(1)}`
  for (let i = 1; i < pts.length; i++) {
    const dx = (pts[i].x - pts[i - 1].x) * 0.38
    line += ` C${(pts[i-1].x+dx).toFixed(1)},${pts[i-1].y.toFixed(1)} ${(pts[i].x-dx).toFixed(1)},${pts[i].y.toFixed(1)} ${pts[i].x.toFixed(1)},${pts[i].y.toFixed(1)}`
  }
  return { line, fill: `${line} L${w},${h} L0,${h} Z`, pts }
}

// Use hourly48h for main trend chart; fall back to daily if empty
const trendGranularity = ref('hourly')   // 'hourly' | 'daily'
const trendData = computed(() => {
  if (trendGranularity.value === 'daily') return trends.value
  return hourly48h.value.length ? hourly48h.value : trends.value
})
const trendChart  = computed(() => smoothPath(trendData.value, 'tokens'))
const reqChart    = computed(() => smoothPath(trendData.value, 'requests'))
const latChart    = computed(() => smoothPath(hourly48h.value.filter(h => h.avg_latency > 0), 'avg_latency'))

// ── Stats helpers ─────────────────────────────────────────────────────────────
const trend14Total = computed(() => trends.value.reduce((s, d) => s + d.tokens, 0))
const avgTokensPerReq = computed(() => {
  const reqs = trends.value.reduce((s, d) => s + d.requests, 0)
  const toks = trends.value.reduce((s, d) => s + d.tokens, 0)
  return reqs ? Math.round(toks / reqs) : 0
})
const peakHour = computed(() => hourly48h.value.length ? hourly48h.value.reduce((a, b) => a.tokens > b.tokens ? a : b, hourly48h.value[0]) : null)
const trendGrowth = computed(() => {
  if (trends.value.length < 8) return null
  const recent = trends.value.slice(-7).reduce((s, d) => s + d.tokens, 0)
  const prev   = trends.value.slice(-14, -7).reduce((s, d) => s + d.tokens, 0)
  return prev ? Math.round((recent - prev) / prev * 100) : null
})
// Avg latency from 48h data
const avgLatency48h = computed(() => {
  const valid = hourly48h.value.filter(h => h.avg_latency > 0 && h.requests > 0)
  if (!valid.length) return 0
  const totalReqs = valid.reduce((s, h) => s + h.requests, 0)
  const totalLat  = valid.reduce((s, h) => s + h.avg_latency * h.requests, 0)
  return totalReqs ? Math.round(totalLat / totalReqs) : 0
})

// ── Quota summary ─────────────────────────────────────────────────────────────
const quotaSummary = computed(() => {
  const accs = accountsUsage.value
  if (!accs.length) return null
  let totalEnt = 0, totalRem = 0, unlimitedCount = 0
  const rows = []
  for (const a of accs) {
    const q = a.quota?.premium_interactions
    if (!q) continue
    if (q.unlimited) { unlimitedCount++; continue }
    const ent = q.entitlement || 0
    const rem = q.remaining || 0
    totalEnt += ent
    totalRem += rem
    rows.push({
      login: a.github_login,
      remaining: rem,
      entitlement: ent,
      pct: ent > 0 ? Math.min(100, rem / ent * 100) : 100,
      resetDate: a.quota_reset_date,
    })
  }
  rows.sort((a, b) => a.pct - b.pct)   // most critical first
  const pct = totalEnt > 0 ? Math.min(100, totalRem / totalEnt * 100) : 100
  const nearestReset = rows[0]?.resetDate || accs[0]?.quota_reset_date || null
  return { totalEnt, totalRem, pct, rows: rows.slice(0, 5), unlimitedCount, nearestReset }
})
function quotaArcColor(pct) {
  if (pct > 60) return '#00e5a0'
  if (pct > 30) return '#fbbf24'
  return '#f87171'
}
function quotaBarColor(pct) {
  if (pct > 60) return 'rgba(0,229,160,0.7)'
  if (pct > 30) return 'rgba(251,191,36,0.7)'
  return 'rgba(248,113,113,0.7)'
}
const usersTotalTokens  = computed(() => Math.max(1, mergedUsersUsage.value.reduce((s, u) => s + u.copilot_tokens + u.ext_tokens, 0)))
const hourlyMax         = computed(() => Math.max(...hourlyToday.value.map(h => h.tokens), 1))
const currentHour       = computed(() => new Date().getHours())
const avgTokPerReqToday = computed(() => animTodayRequests.value ? Math.round(animTodayTokens.value / animTodayRequests.value) : 0)
// Top 3 users for mini leaderboard
const topUsers = computed(() => mergedUsersUsage.value.slice(0, 5))
const topUsersMax = computed(() => Math.max(1, ...topUsers.value.map(u => u.copilot_tokens + u.ext_tokens)))
// Model usage efficiency: output/input ratio
const modelEfficiency = computed(() => {
  return [...copilotModelUsage.value]
    .filter(m => m.prompt_tokens > 0)
    .map(m => ({ ...m, ratio: +(m.completion_tokens / m.prompt_tokens).toFixed(3) }))
    .sort((a, b) => b.tokens - a.tokens)
    .slice(0, 6)
})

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
function fmtTime(ts) { return ts ? dayjs.unix(ts).format('MM-DD HH:mm') : '—' }
function latencyColor(ms) {
  if (!ms) return 'rgba(255,255,255,0.2)'
  if (ms < 5000)  return '#00e5a0'
  if (ms < 20000) return '#fbbf24'
  return '#fb7185'
}
function avatarHue(username) {
  let h = 0
  for (const c of (username || '')) h = (h * 31 + c.charCodeAt(0)) % 360
  return h
}
function toggleUser(u) {
  expandedUsers.value.has(u) ? expandedUsers.value.delete(u) : expandedUsers.value.add(u)
  expandedUsers.value = new Set(expandedUsers.value)
}
function toggleAccount(l) {
  expandedAccounts.value.has(l) ? expandedAccounts.value.delete(l) : expandedAccounts.value.add(l)
  expandedAccounts.value = new Set(expandedAccounts.value)
}
function miniMax(daily) { return Math.max(...(daily || []).map(d => d.tokens), 1) }
function miniBarH(v, mx) { return Math.max(3, Math.round(v / mx * 30)) }
function onTrendMove(e) {
  const r = e.currentTarget.getBoundingClientRect()
  const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width))
  hoveredTrend.value = Math.round(frac * (trendData.value.length - 1))
}
function onTrendLeave() { hoveredTrend.value = null }
function onLatMove(e) {
  const r = e.currentTarget.getBoundingClientRect()
  const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width))
  const data = hourly48h.value.filter(h => h.avg_latency > 0)
  hoveredLat.value = Math.round(frac * (data.length - 1))
}
function onLatLeave() { hoveredLat.value = null }
</script>

<template>
  <div class="space-y-3 animate-fade-in">

    <!-- ── Header ─────────────────────────────────────────────────────────── -->
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-white tracking-tight">用量看板</h1>
        <p class="text-white/30 text-xs mt-0.5">近 30 天 · 实时统计</p>
      </div>
      <div class="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs"
        :style="wsConnected
          ? 'background:rgba(0,229,160,0.08);border:1px solid rgba(0,229,160,0.2);color:#00e5a0;'
          : 'background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);color:rgba(255,255,255,0.3);'">
        <component :is="wsConnected ? Wifi : WifiOff" class="w-3 h-3" />
        <span>{{ wsConnected ? '实时' : '已断开' }}</span>
        <span v-if="wsConnected" class="w-1.5 h-1.5 rounded-full bg-[#00e5a0] dot-pulse ml-0.5" />
      </div>
    </div>

    <!-- ── Warning ────────────────────────────────────────────────────────── -->
    <div v-if="!hasGithubAccount"
      class="flex items-center gap-3 rounded-xl p-3.5 border"
      style="background:rgba(255,160,0,0.06);border-color:rgba(255,160,0,0.2);">
      <AlertTriangle class="w-4 h-4 flex-shrink-0" style="color:#ffaa00;" />
      <p class="text-xs flex-1" style="color:rgba(255,200,100,0.8);">
        尚未贡献 Copilot 账号，<strong style="color:#ffcc44;">API Key 调用将返回 403</strong>，请至少添加一个账号。
      </p>
      <router-link to="/accounts"
        class="shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold whitespace-nowrap"
        style="background:linear-gradient(135deg,#ffaa00,#ff6600);color:#0a0a0a;">
        <UserPlus class="w-3 h-3" />去添加
      </router-link>
    </div>

    <!-- ── Live stats strip ───────────────────────────────────────────────── -->
    <div class="rounded-xl px-5 py-3 flex flex-wrap items-center gap-x-6 gap-y-2"
      style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">
      <!-- Pool health -->
      <div class="flex items-center gap-3" style="border-right:1px solid rgba(255,255,255,0.07);padding-right:1.5rem;">
        <span class="text-xs text-white/30">Copilot池</span>
        <div v-for="item in [
          {val:animPoolActive,  dot:'#00e5a0', label:'活跃', pulse:true},
          {val:animPoolLimited, dot:'#fbbf24', label:'限速', pulse:false},
          {val:animPoolError,   dot:'#fb7185', label:'错误', pulse:false},
        ]" :key="item.label" class="flex items-center gap-1.5">
          <span class="w-1.5 h-1.5 rounded-full flex-shrink-0"
            :class="item.pulse&&item.val>0?'dot-pulse':''"
            :style="{background:item.dot}" />
          <span class="text-sm font-bold stat-number" :style="{color:item.val>0?'#fff':'rgba(255,255,255,0.3)'}">{{ item.val }}</span>
          <span class="text-xs text-white/30">{{ item.label }}</span>
        </div>
      </div>
      <!-- Users -->
      <div class="flex items-center gap-1.5">
        <span class="text-base font-bold stat-number" style="color:#a78bfa;">{{ animUsers }}</span>
        <span class="text-xs text-white/30">用户</span>
      </div>
      <div class="hidden sm:block w-px h-4" style="background:rgba(255,255,255,0.07);" />
      <!-- Today tokens + requests + avg -->
      <div class="flex items-baseline gap-3 ml-auto flex-wrap">
        <span class="text-xs text-white/30">今日</span>
        <span class="text-lg font-bold stat-number" style="color:#fbbf24;">{{ fmt(animTodayTokens) }}</span>
        <span class="text-xs text-white/30">tokens</span>
        <span class="text-base font-semibold stat-number text-white/60">{{ animTodayRequests }}</span>
        <span class="text-xs text-white/30">次</span>
        <span v-if="avgTokPerReqToday" class="text-xs text-white/20 hidden sm:block">≈ {{ fmt(avgTokPerReqToday) }}/次</span>
      </div>
    </div>

    <!-- ── Insight cards (NEW) ─────────────────────────────────────────────── -->
    <div v-if="!loading || summary" class="grid grid-cols-1 sm:grid-cols-3 gap-3">

      <!-- Card 1: Pool ring gauge -->
      <div class="rounded-xl p-4 flex items-center gap-4"
        style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">
        <!-- SVG ring -->
        <div class="relative flex-shrink-0 w-[76px] h-[76px]">
          <svg viewBox="0 0 100 100" class="w-full h-full">
            <!-- background track -->
            <circle cx="50" cy="50" :r="GAUGE_R" fill="none"
              stroke="rgba(255,255,255,0.05)" stroke-width="10" />
            <!-- error arc -->
            <circle v-if="summary?.pool?.error"
              cx="50" cy="50" :r="GAUGE_R" fill="none" stroke="#fb7185" stroke-width="10"
              stroke-linecap="round"
              :stroke-dasharray="`${GAUGE_C * (summary.pool.error / Math.max(summary.pool.total, 1))} ${GAUGE_C}`"
              :stroke-dashoffset="`${-(GAUGE_C * poolUtil)}`"
              transform="rotate(-90 50 50)"
              style="transition:stroke-dasharray 0.8s ease;" />
            <!-- limited arc -->
            <circle v-if="summary?.pool?.rate_limited"
              cx="50" cy="50" :r="GAUGE_R" fill="none" stroke="#fbbf24" stroke-width="10"
              stroke-linecap="round"
              :stroke-dasharray="`${GAUGE_C * (summary.pool.rate_limited / Math.max(summary.pool.total, 1))} ${GAUGE_C}`"
              :stroke-dashoffset="`${-(GAUGE_C * (poolUtil + (summary.pool.error||0)/Math.max(summary.pool.total,1)))}`"
              transform="rotate(-90 50 50)"
              style="transition:stroke-dasharray 0.8s ease;" />
            <!-- active arc -->
            <circle cx="50" cy="50" :r="GAUGE_R" fill="none" stroke="#00e5a0" stroke-width="10"
              stroke-linecap="round"
              :stroke-dasharray="`${GAUGE_C * poolUtil} ${GAUGE_C}`"
              transform="rotate(-90 50 50)"
              style="transition:stroke-dasharray 0.9s cubic-bezier(0.34,1.56,0.64,1);" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
            <span class="text-sm font-bold text-white leading-none">{{ Math.round(poolUtil * 100) }}%</span>
            <span class="text-[9px] text-white/30 mt-0.5">活跃率</span>
          </div>
        </div>
        <!-- legend -->
        <div>
          <p class="text-xs font-medium text-white/40 mb-2.5">Copilot 池</p>
          <div class="space-y-1.5">
            <div v-for="item in [
              {val:animPoolActive,  dot:'#00e5a0', label:'活跃', total: summary?.pool?.total},
              {val:animPoolLimited, dot:'#fbbf24', label:'限速'},
              {val:animPoolError,   dot:'#fb7185', label:'错误'},
            ]" :key="item.label" class="flex items-center gap-2">
              <span class="w-2 h-2 rounded-full flex-shrink-0" :style="{background:item.dot}" />
              <span class="text-sm font-bold stat-number text-white">{{ item.val }}</span>
              <span class="text-xs text-white/35">{{ item.label }}</span>
              <span v-if="item.total" class="text-xs text-white/20">/ {{ item.total }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Card 2: Model distribution donut -->
      <div class="rounded-xl p-4 flex items-center gap-3"
        style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">
        <!-- Donut SVG -->
        <div class="flex-shrink-0 relative">
          <svg viewBox="0 0 80 80" class="w-[76px] h-[76px]">
            <g v-if="donutSegments.length">
              <circle v-for="(seg, i) in donutSegments" :key="i"
                cx="40" cy="40" r="30" fill="none"
                :stroke="seg.color" stroke-width="9"
                :stroke-dasharray="`${seg.dash.toFixed(2)} ${seg.C.toFixed(2)}`"
                :transform="`rotate(${seg.rotDeg.toFixed(1)} 40 40)`"
                :style="{transition:'stroke-dasharray 0.9s ease', opacity: hoveredDonut===null||hoveredDonut===i ? 1 : 0.3, cursor:'pointer'}"
                @mouseenter="hoveredDonut=i" @mouseleave="hoveredDonut=null" />
              <circle cx="40" cy="40" r="22" fill="#0d1828" />
              <template v-if="hoveredDonut!==null && donutSegments[hoveredDonut]">
                <text x="40" y="36" text-anchor="middle"
                  fill="rgba(255,255,255,0.9)" font-size="7" font-weight="600">
                  {{ (donutSegments[hoveredDonut].frac * 100).toFixed(1) }}%
                </text>
                <text x="40" y="47" text-anchor="middle"
                  fill="rgba(255,255,255,0.35)" font-size="6" letter-spacing="0.3">
                  {{ fmt(donutSegments[hoveredDonut].tokens) }}
                </text>
              </template>
              <template v-else>
                <text x="40" y="37" text-anchor="middle"
                  fill="rgba(255,255,255,0.7)" font-size="10" font-weight="600">
                  {{ donutSegments.length }}
                </text>
                <text x="40" y="48" text-anchor="middle"
                  fill="rgba(255,255,255,0.28)" font-size="7" letter-spacing="0.5">
                  MODELS
                </text>
              </template>
            </g>
            <g v-else>
              <circle cx="40" cy="40" r="30" fill="none" stroke="rgba(255,255,255,0.05)" stroke-width="9"/>
              <text x="40" y="44" text-anchor="middle" fill="rgba(255,255,255,0.2)" font-size="8">暂无</text>
            </g>
          </svg>
          <!-- Hover tooltip -->
          <div v-if="hoveredDonut!==null && donutSegments[hoveredDonut]"
            class="absolute left-full ml-2 top-1/2 -translate-y-1/2 z-20 pointer-events-none"
            style="white-space:nowrap;">
            <div class="rounded-lg px-2.5 py-1.5 text-xs shadow-xl"
              style="background:rgba(10,18,34,0.95);border:1px solid rgba(255,255,255,0.12);">
              <div class="font-mono font-semibold text-white/90 mb-0.5">{{ donutSegments[hoveredDonut].model }}</div>
              <div class="text-white/40">{{ donutSegments[hoveredDonut].provider_name }}</div>
              <div class="text-white/60 mt-0.5">{{ fmt(donutSegments[hoveredDonut].tokens) }} tokens</div>
              <div class="text-white/40">{{ donutSegments[hoveredDonut].requests }} 次请求</div>
            </div>
          </div>
        </div>
        <!-- Legend -->
        <div class="flex-1 min-w-0">
          <p class="text-xs text-white/35 mb-2">热门模型</p>
          <div class="space-y-1.5">
            <div v-for="(m, i) in topModels.slice(0, 4)" :key="m.model"
              class="flex items-center gap-1.5 cursor-default"
              @mouseenter="hoveredDonut=i" @mouseleave="hoveredDonut=null">
              <span class="w-2 h-2 rounded-full flex-shrink-0 transition-transform"
                :style="{background:m.color, transform: hoveredDonut===i ? 'scale(1.4)' : 'scale(1)'}" />
              <span class="text-[11px] text-white/60 flex-1 truncate font-mono"
                :style="{color: hoveredDonut===i ? m.color : ''}">{{ m.model }}</span>
              <span v-if="m.provider_name && m.source==='provider'"
                class="text-[9px] text-white/25 flex-shrink-0 hidden sm:block">{{ m.provider_name }}</span>
              <span class="text-[11px] font-mono tabular-nums ml-1 flex-shrink-0" :style="{color: m.color + 'cc'}">
                {{ fmt(m.tokens) }}
              </span>
            </div>
            <div v-if="!topModels.length" class="text-xs text-white/20 py-1">暂无数据</div>
          </div>
        </div>
      </div>

      <!-- Card 3: Hourly today activity -->
      <div class="rounded-xl p-4"
        style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">
        <div class="flex items-center justify-between mb-3">
          <p class="text-xs text-white/35">今日时段分布</p>
          <div class="flex items-center gap-2">
            <span class="text-[11px] text-white/20">{{ currentHour }}:xx</span>
            <span class="w-1.5 h-1.5 rounded-full bg-[#fbbf24] dot-pulse" />
          </div>
        </div>
        <!-- 24h bar chart -->
        <div class="flex items-end gap-[1.5px]" style="height:44px;">
          <div v-for="h in hourlyToday" :key="h.hour"
            class="flex-1 flex flex-col justify-end group relative cursor-default">
            <!-- tooltip -->
            <div class="absolute bottom-full mb-1.5 left-1/2 -translate-x-1/2 hidden group-hover:flex z-20 flex-col items-center whitespace-nowrap px-2 py-1 rounded-lg text-[10px] pointer-events-none"
              style="background:#1a2840;border:1px solid rgba(255,255,255,0.1);color:#dde5f0;box-shadow:0 4px 16px rgba(0,0,0,0.5);">
              <span class="text-white/40">{{ String(h.hour).padStart(2,'0') }}:00</span>
              <span class="font-bold" :style="{color: h.hour===currentHour ? '#fbbf24' : '#00d4ff'}">
                {{ fmt(h.tokens) }}
              </span>
              <span class="text-white/30">{{ h.requests }}次</span>
            </div>
            <!-- bar -->
            <div class="w-full rounded-[2px] transition-all duration-300"
              :style="{
                height: Math.max(h.tokens>0?2:1, Math.round(h.tokens / hourlyMax * 40)) + 'px',
                background: h.hour === currentHour
                  ? 'linear-gradient(180deg,#fbbf24,#b45309)'
                  : h.tokens > 0
                    ? 'linear-gradient(180deg,rgba(0,212,255,0.7),rgba(0,85,128,0.5))'
                    : 'rgba(255,255,255,0.04)',
                boxShadow: h.hour === currentHour && h.tokens > 0 ? '0 -2px 8px rgba(251,191,36,0.5)' : 'none',
              }" />
          </div>
        </div>
        <div class="flex justify-between mt-1.5 px-0.5">
          <span class="text-[9px] text-white/20">0h</span>
          <span class="text-[9px] text-white/20">6h</span>
          <span class="text-[9px] text-white/20">12h</span>
          <span class="text-[9px] text-white/20">18h</span>
          <span class="text-[9px] text-white/20">23h</span>
        </div>
        <!-- daily total -->
        <div class="mt-2 pt-2 border-t flex justify-between items-center" style="border-color:rgba(255,255,255,0.05);">
          <span class="text-[10px] text-white/25">今日合计</span>
          <span class="text-xs font-bold stat-number" style="color:#fbbf24;">
            {{ fmt(hourlyToday.reduce((s, h) => s + h.tokens, 0)) }} tok
            · {{ hourlyToday.reduce((s, h) => s + h.requests, 0) }} 次
          </span>
        </div>
      </div>
    </div>

    <!-- ── Shimmer while loading ───────────────────────────────────────────── -->
    <div v-if="loading && !summary" class="rounded-2xl h-64 shimmer"
      style="background:rgba(15,24,41,0.5);border:1px solid rgba(255,255,255,0.04);" />

    <!-- ── Main card: 3 tabs ──────────────────────────────────────────────── -->
    <div v-else class="rounded-2xl overflow-hidden"
      style="background:rgba(15,24,41,0.7);border:1px solid rgba(255,255,255,0.06);">

      <!-- Tab bar -->
      <div class="flex border-b border-white/5">
        <button v-for="tab in [
          {k:'trends',   l:'使用趋势', i:TrendingUp},
          {k:'users',    l:'用户用量', i:Users},
          {k:'backends', l:'接入后端', i:Cpu},
        ]" :key="tab.k" @click="activeTab=tab.k"
          class="flex items-center gap-2 px-5 py-3.5 text-sm font-medium transition-all border-b-2 whitespace-nowrap"
          :class="activeTab===tab.k ? 'text-white border-[#00d4ff]' : 'text-white/30 border-transparent hover:text-white/60'">
          <component :is="tab.i" class="w-4 h-4" />{{ tab.l }}
        </button>
      </div>

      <div class="p-5">

        <!-- ── Trends ─────────────────────────────────────────────────────── -->
        <div v-if="activeTab==='trends'">
          <!-- Stats row -->
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mb-5">
            <div v-for="stat in [
              { label:'14天总计',  val: fmt(trend14Total),   color:'#00d4ff'  },
              { label:'日均用量',  val: fmt(Math.round(trend14Total / (trends.length || 1))), color:'#a78bfa' },
              { label:'均值/次',   val: fmt(avgTokensPerReq), color:'#00e5a0' },
              { label:'近7天环比', val: trendGrowth !== null ? (trendGrowth > 0 ? '+' : '') + trendGrowth + '%' : '—',
                color: trendGrowth > 0 ? '#00e5a0' : trendGrowth < 0 ? '#fb7185' : '#fbbf24' },
            ]" :key="stat.label"
              class="rounded-xl px-3.5 py-2.5"
              style="background:rgba(255,255,255,0.025);border:1px solid rgba(255,255,255,0.05);">
              <p class="text-[10px] text-white/30 mb-0.5">{{ stat.label }}</p>
              <p class="text-lg font-bold stat-number leading-tight" :style="{color:stat.color}">{{ stat.val }}</p>
            </div>
          </div>

          <!-- SVG area chart — 48h hourly -->
          <div v-if="trendData.length"
            class="relative rounded-xl overflow-hidden select-none"
            style="background:rgba(0,0,0,0.18);padding:12px 0 4px;"
            @mousemove="onTrendMove" @mouseleave="onTrendLeave">
            <svg class="w-full" viewBox="0 0 560 72" preserveAspectRatio="none"
              style="height:80px;display:block;cursor:crosshair;">
              <defs>
                <linearGradient id="tokGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%"   stop-color="#00d4ff" stop-opacity="0.32"/>
                  <stop offset="100%" stop-color="#00d4ff" stop-opacity="0.02"/>
                </linearGradient>
                <linearGradient id="reqGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%"   stop-color="#fbbf24" stop-opacity="0.18"/>
                  <stop offset="100%" stop-color="#fbbf24" stop-opacity="0"/>
                </linearGradient>
              </defs>
              <path :d="trendChart.fill" fill="url(#tokGrad)" />
              <path :d="reqChart.fill"   fill="url(#reqGrad)" />
              <path :d="trendChart.line" fill="none" stroke="#00d4ff"
                stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
              <path :d="reqChart.line"   fill="none" stroke="#fbbf24"
                stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round"
                opacity="0.6" stroke-dasharray="4 2.5"/>
              <template v-if="hoveredTrend !== null && trendChart.pts[hoveredTrend]">
                <line :x1="trendChart.pts[hoveredTrend].x" y1="4"
                      :x2="trendChart.pts[hoveredTrend].x" y2="72"
                  stroke="rgba(255,255,255,0.12)" stroke-width="1" stroke-dasharray="3 2.5"/>
                <circle :cx="trendChart.pts[hoveredTrend].x" :cy="trendChart.pts[hoveredTrend].y"
                  r="3.5" fill="#00d4ff" stroke="#0d1828" stroke-width="2"/>
                <circle v-if="reqChart.pts[hoveredTrend]"
                        :cx="reqChart.pts[hoveredTrend].x" :cy="reqChart.pts[hoveredTrend].y"
                  r="2.5" fill="#fbbf24" stroke="#0d1828" stroke-width="1.5"/>
              </template>
            </svg>
            <!-- hover tooltip -->
            <div v-if="hoveredTrend !== null && trendData[hoveredTrend]"
              class="absolute top-2 pointer-events-none z-10 px-3 py-2 rounded-xl text-xs"
              style="background:rgba(18,32,58,0.96);border:1px solid rgba(255,255,255,0.12);box-shadow:0 8px 24px rgba(0,0,0,0.5);"
              :style="{
                left: trendChart.pts?.[hoveredTrend]
                  ? `clamp(6px, calc(${(trendChart.pts[hoveredTrend].x/560*100).toFixed(1)}% - 60px), calc(100% - 140px))`
                  : '6px'
              }">
              <p class="text-white/40 text-[10px] mb-1.5">
                {{ trendData[hoveredTrend].label || trendData[hoveredTrend].date }}
              </p>
              <div class="flex items-center gap-2">
                <span class="w-2 h-0.5 bg-[#00d4ff] inline-block rounded-full"/>
                <span class="font-bold text-[#00d4ff]">{{ fmt(trendData[hoveredTrend].tokens) }}</span>
                <span class="text-white/35">tokens</span>
              </div>
              <div class="flex items-center gap-2 mt-0.5">
                <span class="w-2 inline-block rounded-full" style="height:1px;border-top:1px dashed #fbbf24;"/>
                <span class="font-medium text-[#fbbf24]">{{ trendData[hoveredTrend].requests }}</span>
                <span class="text-white/35">次</span>
              </div>
            </div>
          </div>

          <!-- X-axis labels -->
          <div v-if="trendData.length" class="flex mt-1 px-0.5 overflow-hidden">
            <div v-for="(item, i) in trendData" :key="i"
              class="flex-1 text-center text-[10px] text-white/20 truncate">
              {{ trendGranularity === 'hourly'
                  ? ((i===0 || i===trendData.length-1 || i%6===0) ? (item.label?.split(' ')[1] || '') : '')
                  : ((i===0 || i===trendData.length-1 || i%3===0) ? (item.date?.slice(5) || '') : '') }}
            </div>
          </div>
          <div v-if="trendData.length" class="flex items-center gap-4 mt-3 px-1 flex-wrap">
            <div class="flex items-center gap-1.5">
              <div class="w-5 h-0.5 bg-[#00d4ff] rounded-full"/>
              <span class="text-[11px] text-white/35">Tokens</span>
            </div>
            <div class="flex items-center gap-1.5">
              <div class="w-5 rounded-full" style="height:1px;border-top:1px dashed #fbbf24;opacity:0.6;"/>
              <span class="text-[11px] text-white/35">请求数</span>
            </div>
            <div v-if="peakHour && trendGranularity==='hourly'" class="text-[11px] text-white/25">
              峰值 <span style="color:rgba(0,212,255,0.6);">{{ peakHour.label?.split(' ')[1] || '—' }}</span>
              <span class="font-mono ml-1 font-semibold" style="color:#00d4ff;">{{ fmt(peakHour.tokens) }}</span>
            </div>
            <!-- Granularity toggle -->
            <div class="ml-auto flex rounded-lg overflow-hidden" style="border:1px solid rgba(255,255,255,0.08);">
              <button v-for="opt in [{v:'hourly',l:'48h·时'},{v:'daily',l:'14d·日'}]" :key="opt.v"
                @click="trendGranularity=opt.v"
                class="px-2.5 py-1 text-[11px] transition-all"
                :style="trendGranularity===opt.v
                  ? 'background:rgba(0,212,255,0.12);color:#00d4ff;'
                  : 'background:rgba(255,255,255,0.02);color:rgba(255,255,255,0.3);'">
                {{ opt.l }}
              </button>
            </div>
          </div>

          <!-- Bottom row: latency trend + user leaderboard -->
          <div class="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">

            <!-- ── 配额速览 ─────────────────────────────────────────── -->
            <div class="rounded-xl flex flex-col overflow-hidden"
              style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.05);min-height:140px;position:relative;">

              <!-- subtle grid texture -->
              <div class="absolute inset-0 pointer-events-none" style="
                background-image:repeating-linear-gradient(0deg,transparent,transparent 19px,rgba(255,255,255,0.015) 19px,rgba(255,255,255,0.015) 20px),
                  repeating-linear-gradient(90deg,transparent,transparent 19px,rgba(255,255,255,0.015) 19px,rgba(255,255,255,0.015) 20px);
              "/>

              <!-- header -->
              <div class="relative flex items-center justify-between px-3.5 pt-3 pb-1.5 flex-shrink-0">
                <span class="text-[10px] text-white/30 uppercase tracking-widest flex items-center gap-1.5">
                  <Database class="w-3 h-3 flex-shrink-0" style="color:#00d4ff;" />
                  配额速览
                </span>
                <span v-if="quotaSummary?.nearestReset" class="text-[9px] font-mono"
                  style="color:rgba(255,255,255,0.2);letter-spacing:0.04em;">
                  重置 {{ quotaSummary.nearestReset.slice(5) }}
                </span>
              </div>

              <!-- content -->
              <div v-if="quotaSummary" class="relative flex items-center gap-3 px-3.5 pb-3.5 flex-1">

                <!-- Arc gauge -->
                <div class="relative flex-shrink-0" style="width:76px;height:76px;">
                  <svg width="76" height="76" viewBox="0 0 76 76" style="overflow:visible;">
                    <defs>
                      <filter id="qGlow">
                        <feGaussianBlur stdDeviation="2.5" result="coloredBlur"/>
                        <feMerge><feMergeNode in="coloredBlur"/><feMergeNode in="SourceGraphic"/></feMerge>
                      </filter>
                    </defs>
                    <!-- track -->
                    <circle cx="38" cy="38" r="28" fill="none"
                      stroke="rgba(255,255,255,0.05)" stroke-width="5.5"/>
                    <!-- tick marks -->
                    <circle cx="38" cy="38" r="28" fill="none"
                      stroke="rgba(255,255,255,0.04)" stroke-width="5.5"
                      stroke-dasharray="1 17.5" transform="rotate(-90 38 38)"/>
                    <!-- filled arc -->
                    <circle cx="38" cy="38" r="28" fill="none"
                      :stroke="quotaArcColor(quotaSummary.pct)"
                      stroke-width="5.5"
                      stroke-linecap="round"
                      :stroke-dasharray="`${2*Math.PI*28*quotaSummary.pct/100} ${2*Math.PI*28}`"
                      transform="rotate(-90 38 38)"
                      filter="url(#qGlow)"
                      style="transition:stroke-dasharray 1.2s cubic-bezier(.4,0,.2,1);"/>
                  </svg>
                  <!-- center text -->
                  <div class="absolute inset-0 flex flex-col items-center justify-center" style="pointer-events:none;">
                    <span class="text-sm font-bold leading-none font-mono"
                      :style="{color: quotaArcColor(quotaSummary.pct)}">
                      {{ Math.round(quotaSummary.pct) }}<span class="text-[9px] opacity-60">%</span>
                    </span>
                    <span class="text-[8px] mt-0.5" style="color:rgba(255,255,255,0.22);letter-spacing:0.06em;">剩余</span>
                  </div>
                </div>

                <!-- right side -->
                <div class="flex-1 min-w-0 flex flex-col gap-1.5 justify-center">

                  <!-- total numbers -->
                  <div class="flex items-baseline gap-1 mb-0.5">
                    <span class="text-sm font-bold font-mono leading-none"
                      :style="{color: quotaArcColor(quotaSummary.pct)}">
                      {{ quotaSummary.totalRem.toLocaleString() }}
                    </span>
                    <span class="text-[10px] font-mono" style="color:rgba(255,255,255,0.2);">
                      / {{ quotaSummary.totalEnt.toLocaleString() }}
                    </span>
                    <span class="text-[9px] ml-auto" style="color:rgba(255,255,255,0.18);">premium</span>
                  </div>

                  <!-- per-account micro bars -->
                  <div class="space-y-[5px]">
                    <div v-for="row in quotaSummary.rows.slice(0,4)" :key="row.login"
                      class="flex items-center gap-1.5 group">
                      <!-- avatar dot -->
                      <span class="w-[6px] h-[6px] rounded-full flex-shrink-0 transition-all"
                        :style="{background: quotaArcColor(row.pct), boxShadow: `0 0 4px ${quotaArcColor(row.pct)}60`}"/>
                      <!-- login -->
                      <span class="text-[9px] w-[68px] truncate flex-shrink-0 transition-colors"
                        style="color:rgba(255,255,255,0.28);"
                        :title="row.login">{{ row.login }}</span>
                      <!-- bar -->
                      <div class="flex-1 h-[3px] rounded-full overflow-hidden"
                        style="background:rgba(255,255,255,0.05);">
                        <div class="h-full rounded-full transition-all duration-1000"
                          :style="{
                            width: `${row.pct}%`,
                            background: quotaBarColor(row.pct),
                            boxShadow: row.pct < 30 ? `0 0 6px ${quotaArcColor(row.pct)}` : 'none'
                          }"/>
                      </div>
                      <!-- remaining count -->
                      <span class="text-[9px] font-mono w-8 text-right flex-shrink-0 tabular-nums"
                        :style="{color: quotaArcColor(row.pct)}">
                        {{ row.remaining }}
                      </span>
                    </div>
                  </div>

                  <!-- unlimited badge -->
                  <div v-if="quotaSummary.unlimitedCount" class="flex items-center gap-1 mt-0.5">
                    <span class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[8px] font-mono"
                      style="background:rgba(0,212,255,0.08);color:rgba(0,212,255,0.5);border:1px solid rgba(0,212,255,0.12);">
                      <span>∞</span>
                      <span>{{ quotaSummary.unlimitedCount }} 无限额</span>
                    </span>
                  </div>
                </div>
              </div>

              <div v-else class="flex-1 flex items-center justify-center text-[10px] pb-3" style="color:rgba(255,255,255,0.12);">暂无配额数据</div>
            </div>

            <!-- Top user leaderboard -->
            <div class="rounded-xl p-3.5" style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.05);">
              <div class="flex items-center justify-between mb-2.5">
                <span class="text-[10px] text-white/30 uppercase tracking-wider">用量排行 Top 5</span>
                <span class="text-[10px] text-white/20">近 30 天</span>
              </div>
              <div class="space-y-2">
                <div v-for="(u, i) in topUsers" :key="u.username" class="flex items-center gap-2.5">
                  <span class="text-[10px] font-bold w-4 text-center flex-shrink-0"
                    :style="i===0?'color:#fbbf24':i===1?'color:#9ca3af':i===2?'color:#b45309':'color:rgba(255,255,255,0.2)'">
                    {{ i + 1 }}
                  </span>
                  <div class="w-5 h-5 rounded-full flex items-center justify-center text-[9px] font-bold flex-shrink-0"
                    :style="`background:hsl(${avatarHue(u.username)},55%,28%);color:#fff;border:1px solid hsl(${avatarHue(u.username)},55%,42%)`">
                    {{ (u.display_name[0]||'?').toUpperCase() }}
                  </div>
                  <div class="flex-1 min-w-0">
                    <div class="flex items-center justify-between mb-0.5">
                      <span class="text-xs text-white/60 truncate">{{ u.display_name }}</span>
                      <span class="text-[11px] font-mono ml-2 flex-shrink-0"
                        :style="i===0?'color:#fbbf24':i===1?'color:#9ca3af':i===2?'color:#b45309':'color:rgba(255,255,255,0.3)'">
                        {{ fmt(u.copilot_tokens + u.ext_tokens) }}
                      </span>
                    </div>
                    <div class="h-[3px] rounded-full overflow-hidden" style="background:rgba(255,255,255,0.05);">
                      <div class="h-full rounded-full transition-all duration-700"
                        :style="{
                          width: ((u.copilot_tokens+u.ext_tokens)/topUsersMax*100).toFixed(1)+'%',
                          background: i===0 ? 'linear-gradient(90deg,#fbbf24,#f59e0b)'
                                    : i===1 ? 'linear-gradient(90deg,#9ca3af,#6b7280)'
                                    : i===2 ? 'linear-gradient(90deg,#b45309,#92400e)'
                                    : 'linear-gradient(90deg,#00d4ff55,#005580)',
                        }" />
                    </div>
                  </div>
                </div>
                <div v-if="!topUsers.length" class="text-xs text-white/20 text-center py-2">暂无数据</div>
              </div>
            </div>
          </div>

          <div v-if="!trendData.length" class="py-12 text-center text-white/25 text-sm">暂无趋势数据</div>
        </div>

        <!-- ── Users ──────────────────────────────────────────────────────── -->
        <div v-if="activeTab==='users'">
          <div v-if="mergedUsersUsage.length" class="space-y-1.5">
            <template v-for="u in mergedUsersUsage" :key="u.username">
              <div class="rounded-xl overflow-visible" style="border:1px solid rgba(255,255,255,0.05);">
                <div class="flex items-center gap-3 px-4 py-2.5 cursor-pointer select-none transition-colors rounded-xl"
                  :style="expandedUsers.has(u.username)?'background:rgba(0,212,255,0.04)':''"
                  @click="toggleUser(u.username)"
                  @mouseover="!expandedUsers.has(u.username)&&($event.currentTarget.style.background='rgba(255,255,255,0.025)')"
                  @mouseout="!expandedUsers.has(u.username)&&($event.currentTarget.style.background='')">
                  <component :is="expandedUsers.has(u.username)?ChevronDown:ChevronRight"
                    class="w-3.5 h-3.5 flex-shrink-0"
                    :style="expandedUsers.has(u.username)?'color:#00d4ff':'color:rgba(255,255,255,0.2)'" />
                  <!-- name + proportion bar -->
                  <div class="flex-1 min-w-0">
                    <span class="text-sm font-medium text-white/80">{{ u.display_name }}</span>
                    <span v-if="u.display_name!==u.username" class="ml-1.5 text-xs text-white/25">{{ u.username }}</span>
                    <div class="mt-1 h-[3px] rounded-full overflow-hidden" style="background:rgba(255,255,255,0.05);max-width:100px;">
                      <div class="h-full rounded-full transition-all duration-700"
                        :style="{
                          width: ((u.copilot_tokens+u.ext_tokens)/usersTotalTokens*100).toFixed(1)+'%',
                          background: 'linear-gradient(90deg,#00d4ff,#a78bfa)',
                        }" />
                    </div>
                  </div>
                  <div class="text-right hidden sm:block" style="min-width:70px">
                    <p class="text-[10px] text-white/25">Copilot</p>
                    <p class="text-xs stat-number text-white/50">{{ u.copilot_tokens ? fmt(u.copilot_tokens) : '—' }}</p>
                  </div>
                  <div class="text-right hidden sm:block" style="min-width:70px">
                    <p class="text-[10px] text-white/25">第三方</p>
                    <p class="text-xs stat-number" style="color:rgba(167,139,250,0.8);">{{ u.ext_tokens ? fmt(u.ext_tokens) : '—' }}</p>
                  </div>
                  <div class="text-right" style="min-width:72px">
                    <p class="text-[10px] text-white/25">合计</p>
                    <p class="text-sm font-semibold stat-number" style="color:#00d4ff;">{{ fmt(u.copilot_tokens+u.ext_tokens) }}</p>
                  </div>
                  <div class="text-right hidden lg:block" style="min-width:80px">
                    <p class="text-[10px] text-white/25">最后</p>
                    <p class="text-xs text-white/25">{{ fmtTime(u.last_request_at) }}</p>
                  </div>
                </div>

                <!-- Expanded -->
                <div v-if="expandedUsers.has(u.username)" class="border-t px-4 py-3 space-y-4"
                  style="border-color:rgba(255,255,255,0.05);">
                  <!-- Mini trend -->
                  <div v-if="usersModelBreakdown[u.username]?.daily?.length > 1">
                    <p class="text-[10px] text-white/30 uppercase tracking-wider mb-2">使用趋势</p>
                    <div class="flex items-end gap-[3px]" style="height:36px;">
                      <div v-for="d in usersModelBreakdown[u.username].daily" :key="d.date"
                        class="flex-1 flex flex-col justify-end group relative cursor-default">
                        <div class="absolute bottom-full mb-1.5 left-1/2 -translate-x-1/2 hidden group-hover:block z-20 whitespace-nowrap px-2.5 py-1.5 rounded-lg text-xs pointer-events-none"
                          style="background:#1a2840;border:1px solid rgba(255,255,255,0.1);color:#dde5f0;box-shadow:0 6px 20px rgba(0,0,0,0.5);">
                          <span class="text-white/50">{{ d.date.slice(5) }} · </span>
                          <span class="font-bold text-[#00d4ff]">{{ fmt(d.tokens) }}</span>
                          <span class="text-white/40"> / {{ d.requests }}次</span>
                        </div>
                        <div class="w-full rounded-sm transition-all duration-200 group-hover:brightness-125"
                          :style="{
                            height: miniBarH(d.tokens, miniMax(usersModelBreakdown[u.username].daily))+'px',
                            background: d.tokens>0 ? 'linear-gradient(180deg,#00d4ff,#005580)' : 'rgba(255,255,255,0.05)',
                            boxShadow: d.tokens>0 ? '0 -1px 4px rgba(0,212,255,0.3)' : 'none',
                          }" />
                      </div>
                    </div>
                    <div class="flex justify-between mt-1">
                      <span class="text-[10px] text-white/15">{{ usersModelBreakdown[u.username].daily[0]?.date?.slice(5) }}</span>
                      <span class="text-[10px] text-white/15">{{ usersModelBreakdown[u.username].daily.at(-1)?.date?.slice(5) }}</span>
                    </div>
                  </div>
                  <!-- Copilot models -->
                  <div v-if="usersModelBreakdown[u.username]?.copilot_models?.length">
                    <p class="text-[10px] text-white/30 uppercase tracking-wider mb-1.5 flex items-center gap-1">
                      <Cpu class="w-2.5 h-2.5" style="color:#00d4ff;" />Copilot 模型
                    </p>
                    <div class="space-y-0.5">
                      <div v-for="m in usersModelBreakdown[u.username].copilot_models" :key="m.model"
                        class="flex items-center gap-2 py-1 px-2 rounded-lg" style="background:rgba(0,212,255,0.03);">
                        <span class="w-1 h-1 rounded-full flex-shrink-0" style="background:#00d4ff55;" />
                        <span class="text-xs font-mono text-white/55 flex-1 truncate">{{ m.model }}</span>
                        <span class="text-xs text-white/30 stat-number">{{ m.requests }}次</span>
                        <span class="text-[11px] text-white/20 stat-number ml-1">↑{{ fmt(m.prompt_tokens) }}</span>
                        <span class="text-[11px] text-white/20 stat-number ml-0.5">↓{{ fmt(m.completion_tokens) }}</span>
                        <span class="text-xs stat-number font-medium ml-2" style="color:#00d4ff88;">{{ fmt(m.tokens) }}</span>
                      </div>
                    </div>
                  </div>
                  <!-- Ext models -->
                  <div v-if="usersModelBreakdown[u.username]?.ext_models?.length">
                    <p class="text-[10px] text-white/30 uppercase tracking-wider mb-1.5 flex items-center gap-1">
                      <Globe class="w-2.5 h-2.5" style="color:#a78bfa;" />第三方模型
                    </p>
                    <div class="space-y-0.5">
                      <div v-for="m in usersModelBreakdown[u.username].ext_models" :key="`${m.model}-${m.provider_name}`"
                        class="flex items-center gap-2 py-1 px-2 rounded-lg" style="background:rgba(167,139,250,0.03);">
                        <span class="w-1 h-1 rounded-full flex-shrink-0" style="background:rgba(167,139,250,0.4);" />
                        <span class="text-xs font-mono text-white/55 flex-1 truncate">{{ m.model }}</span>
                        <span class="text-[10px] px-1.5 py-0.5 rounded-full"
                          style="background:rgba(167,139,250,0.07);color:rgba(167,139,250,0.55);border:1px solid rgba(167,139,250,0.1);">
                          {{ m.provider_name }}
                        </span>
                        <span class="text-xs text-white/30 stat-number ml-1">{{ m.requests }}次</span>
                        <span class="text-[11px] text-white/20 stat-number ml-1">↑{{ fmt(m.prompt_tokens) }}</span>
                        <span class="text-[11px] text-white/20 stat-number ml-0.5">↓{{ fmt(m.completion_tokens) }}</span>
                        <span class="text-xs stat-number font-medium ml-2" style="color:rgba(167,139,250,0.65);">{{ fmt(m.tokens) }}</span>
                      </div>
                    </div>
                  </div>
                  <div v-if="!usersModelBreakdown[u.username]?.copilot_models?.length && !usersModelBreakdown[u.username]?.ext_models?.length"
                    class="text-xs text-white/20 text-center py-1">暂无模型详情</div>
                </div>
              </div>
            </template>
          </div>
          <div v-else class="py-12 text-center text-white/25 text-sm">暂无用户数据</div>
        </div>

        <!-- ── Backends ───────────────────────────────────────────────────── -->
        <div v-if="activeTab==='backends'" class="space-y-5">

          <!-- Copilot accounts -->
          <div>
            <div class="flex items-center gap-2 mb-2.5">
              <Cpu class="w-3.5 h-3.5" style="color:#00d4ff;" />
              <span class="text-xs font-semibold text-white/50 uppercase tracking-wider">Copilot 账号</span>
              <div v-if="copilotTotalTokens" class="ml-auto text-xs text-white/25">
                合计 <span class="font-mono font-semibold stat-number" style="color:#00d4ff;">{{ fmt(copilotTotalTokens) }}</span>
                · {{ copilotTotalRequests }}次
              </div>
            </div>
            <div v-if="acctLocalUsage.length" class="space-y-1">
              <template v-for="a in acctLocalUsage" :key="a.github_login">
                <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.05);">
                  <div class="flex items-center gap-3 px-4 py-2.5 cursor-pointer select-none transition-colors"
                    :style="expandedAccounts.has(a.github_login)?'background:rgba(0,212,255,0.04)':''"
                    @click="toggleAccount(a.github_login)"
                    @mouseover="!expandedAccounts.has(a.github_login)&&($event.currentTarget.style.background='rgba(255,255,255,0.025)')"
                    @mouseout="!expandedAccounts.has(a.github_login)&&($event.currentTarget.style.background='')">
                    <component :is="expandedAccounts.has(a.github_login)?ChevronDown:ChevronRight"
                      class="w-3.5 h-3.5 flex-shrink-0"
                      :style="expandedAccounts.has(a.github_login)?'color:#00d4ff':'color:rgba(255,255,255,0.2)'" />
                    <img :src="`/avatar/${a.github_login}`"
                      class="w-6 h-6 rounded-md object-cover flex-shrink-0" style="background:rgba(255,255,255,0.08);" />
                    <span class="flex-1 text-sm font-medium text-white/75">{{ a.github_login }}</span>
                    <!-- mini usage bar -->
                    <div class="flex-1 hidden sm:block max-w-[80px]">
                      <div class="h-[3px] rounded-full overflow-hidden" style="background:rgba(255,255,255,0.05);">
                        <div class="h-full rounded-full transition-all duration-700"
                          style="background:linear-gradient(90deg,#00d4ff,#0099cc);"
                          :style="{width: (a.total_tokens/(acctLocalUsage.reduce((s,x)=>s+x.total_tokens,1))*100).toFixed(1)+'%'}" />
                      </div>
                    </div>
                    <div class="text-right hidden sm:block" style="min-width:60px">
                      <p class="text-[10px] text-white/25">请求</p>
                      <p class="text-xs stat-number text-white/45">{{ a.total_requests }}</p>
                    </div>
                    <div class="text-right" style="min-width:72px">
                      <p class="text-[10px] text-white/25">Tokens</p>
                      <p class="text-sm font-semibold stat-number" style="color:#00d4ff;">{{ fmt(a.total_tokens) }}</p>
                    </div>
                    <div class="text-right hidden lg:block" style="min-width:80px">
                      <p class="text-[10px] text-white/25">最后</p>
                      <p class="text-xs text-white/25">{{ fmtTime(a.last_request_at) }}</p>
                    </div>
                  </div>
                  <div v-if="expandedAccounts.has(a.github_login)" class="border-t px-4 py-2.5"
                    style="border-color:rgba(255,255,255,0.05);">
                    <div v-if="acctModelBreakdown[a.github_login]?.length" class="space-y-0.5">
                      <div v-for="m in acctModelBreakdown[a.github_login]" :key="m.model"
                        class="flex items-center gap-2 py-1 px-2 rounded-lg" style="background:rgba(0,212,255,0.03);">
                        <span class="w-1 h-1 rounded-full flex-shrink-0" style="background:#00d4ff55;" />
                        <span class="text-xs font-mono text-white/55 flex-1 truncate">{{ m.model }}</span>
                        <span class="text-xs text-white/30 stat-number">{{ m.requests }}次</span>
                        <span class="text-[11px] text-white/20 stat-number ml-1">↑{{ fmt(m.prompt_tokens) }}</span>
                        <span class="text-[11px] text-white/20 stat-number ml-0.5">↓{{ fmt(m.completion_tokens) }}</span>
                        <span class="text-xs stat-number font-medium ml-2" style="color:#00d4ff88;">{{ fmt(m.tokens) }}</span>
                      </div>
                    </div>
                    <div v-else class="text-xs text-white/20 text-center py-0.5">暂无模型明细</div>
                  </div>
                </div>
              </template>
            </div>
            <div v-else class="py-4 text-center text-white/20 text-xs">暂无账号数据</div>
          </div>

          <!-- Copilot model usage list -->
          <div v-if="copilotModelUsage.length">
            <div class="flex items-center gap-2 mb-2">
              <span class="text-[10px] text-white/30 uppercase tracking-wider">Copilot 模型用量</span>
            </div>
            <!-- horizontal bar chart -->
            <div class="space-y-1.5">
              <div v-for="(m, i) in [...copilotModelUsage].sort((a,b)=>b.tokens-a.tokens)" :key="m.model"
                class="flex items-center gap-3">
                <span class="text-[11px] font-mono text-white/40 truncate" style="min-width:130px;max-width:130px;">
                  {{ m.model.split('@')[0] }}
                </span>
                <div class="flex-1 h-4 rounded-md overflow-hidden relative" style="background:rgba(255,255,255,0.04);">
                  <div class="h-full rounded-md transition-all duration-700"
                    :style="{
                      width: (m.tokens / copilotTotalTokens * 100).toFixed(1)+'%',
                      background: `linear-gradient(90deg,${MODEL_COLORS[i % MODEL_COLORS.length]}88,${MODEL_COLORS[i % MODEL_COLORS.length]}44)`,
                    }" />
                  <span class="absolute inset-0 flex items-center px-2 text-[10px] font-mono"
                    :style="{color: MODEL_COLORS[i % MODEL_COLORS.length] + 'cc'}">
                    {{ fmt(m.tokens) }}
                  </span>
                </div>
                <span class="text-[11px] text-white/25 stat-number" style="min-width:32px;text-align:right;">{{ m.requests }}次</span>
              </div>
            </div>
          </div>

          <div style="border-top:1px solid rgba(255,255,255,0.05);" />

          <!-- Third-party providers -->
          <div>
            <div class="flex items-center gap-2 mb-2.5">
              <Globe class="w-3.5 h-3.5" style="color:#a78bfa;" />
              <span class="text-xs font-semibold text-white/50 uppercase tracking-wider">第三方供应商</span>
            </div>
            <div v-if="providersUsage.length" class="space-y-2">
              <div v-for="prov in providersUsage" :key="prov.provider_id"
                class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.06);">
                <div class="flex items-center gap-3 px-4 py-2.5" style="background:rgba(255,255,255,0.02);">
                  <div class="flex-1 min-w-0 flex items-center gap-2 flex-wrap">
                    <span class="text-sm font-medium text-white/75">{{ prov.provider_name }}</span>
                    <span class="text-[10px] px-1.5 py-0.5 rounded-full"
                      :style="prov.provider_type==='anthropic'
                        ? 'background:rgba(251,146,60,0.07);color:#fb923c;border:1px solid rgba(251,146,60,0.12);'
                        : 'background:rgba(167,139,250,0.06);color:#a78bfa;border:1px solid rgba(167,139,250,0.1);'">
                      {{ prov.provider_type==='anthropic' ? 'Anthropic' : 'OpenAI Compat' }}
                    </span>
                  </div>
                  <span class="text-xs text-white/35 stat-number">{{ prov.total_requests }}次</span>
                  <span class="text-sm font-semibold stat-number ml-3" style="color:#a78bfa;">{{ fmt(prov.total_tokens) }}</span>
                  <span class="hidden sm:block text-xs text-white/20 ml-3">{{ fmtTime(prov.last_request_at) }}</span>
                </div>
                <div v-if="prov.models?.length" class="divide-y divide-white/[0.025]">
                  <div v-for="m in prov.models" :key="m.model_alias"
                    class="flex items-center gap-3 px-4 py-2">
                    <span class="w-1 h-1 rounded-full flex-shrink-0" style="background:rgba(167,139,250,0.4);" />
                    <span class="text-xs font-mono text-white/45 flex-1">{{ m.model_alias }}</span>
                    <span class="text-xs text-white/30 stat-number">{{ m.requests }}次</span>
                    <span class="text-[11px] text-white/20 stat-number ml-1">↑{{ fmt(m.prompt_tokens) }}</span>
                    <span class="text-[11px] text-white/20 stat-number ml-0.5">↓{{ fmt(m.completion_tokens) }}</span>
                    <span class="text-xs stat-number ml-3" style="color:rgba(167,139,250,0.6);">{{ fmt(m.tokens) }}</span>
                  </div>
                </div>
                <div v-else-if="!prov.total_requests" class="px-4 py-2 text-xs text-white/15">暂无使用记录</div>
              </div>
            </div>
            <div v-else class="py-6 text-center text-white/20 text-xs">未配置第三方供应商</div>
          </div>

        </div>
      </div>
    </div>
  </div>
</template>
