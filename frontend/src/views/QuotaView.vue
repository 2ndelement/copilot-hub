<script setup>
import { ref, computed, onMounted } from 'vue'
import { RefreshCw, Cpu, Globe, ChevronDown, Zap, AlertCircle, Copy, Check } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import { copyText } from '@/composables/useClipboard.js'

// ── Data ─────────────────────────────────────────────────────────────────────
const accounts = ref([])
const providers = ref([])
const hubModels = ref({ chat: [], embedding: [], all: [] })
const modelsInfo = ref({})   // id -> rich capabilities
const loading = ref(false)
const stale = ref(false)  // true while a background refresh is in flight
const expandedCopilot = ref(true)
const expandedProviders = ref({})

const QUOTA_LABELS = {
  premium_interactions: '高级交互',
  chat_premium: '高级对话',
  chat: '普通对话',
  completions: '代码补全',
  copilotEditsCodeReview: '代码审查',
}

// 缓存完全在后端（SWR）。前端只做防闪变保护：已有数据时静默后台刷新，不清空显示。
async function load(forceRefresh = false) {
  if (accounts.value.length > 0 && !forceRefresh) {
    stale.value = true
    _refresh().finally(() => { stale.value = false })
    return
  }
  loading.value = true
  await _refresh()
  loading.value = false
}

async function _refresh() {
  try {
    const [a, p, m, mi] = await Promise.all([
      api.getAccountsUsage(),
      api.getHubProviders(),
      api.getAvailableModels(),
      api.getModelsInfo().catch(() => ({ data: { models: [] } })),
    ])
    // 只在新数据非空时替换，避免 API 临时失败导致数据瞬间消失
    if (Array.isArray(a.data) && a.data.length > 0) accounts.value = a.data
    if (Array.isArray(p.data)) providers.value = p.data
    if (m.data) hubModels.value = m.data
    const infoMap = {}
    for (const item of (mi.data?.models || [])) infoMap[item.id] = item
    modelsInfo.value = infoMap
  } catch (e) {
    console.error('QuotaView refresh failed:', e)
    // 保持当前数据不变
  }
}

function fmtTokens(n) {
  if (!n) return null
  return n >= 1000 ? (n / 1000).toFixed(0) + 'K' : String(n)
}

// Model tooltip
const hoveredModelId = ref(null)
const modelTooltipStyle = ref({})
function showModelTip(e, id) {
  hoveredModelId.value = id
  const rect = e.currentTarget.getBoundingClientRect()
  modelTooltipStyle.value = {
    position: 'fixed',
    left: Math.min(rect.left, window.innerWidth - 200) + 'px',
    top: (rect.bottom + 5) + 'px',
    zIndex: 9999,
  }
}

const vendorColor = {
  'Anthropic': '#e07b54', 'OpenAI': '#10a37f',
  'Azure OpenAI': '#0078d4', 'Google': '#4285f4', 'xAI': '#a855f7',
}

onMounted(load)

// ── Copilot pool aggregate ────────────────────────────────────────────────────
const activeAccounts = computed(() => accounts.value.filter(a => a.status === 'active' && a.in_pool))

const copilotAggregate = computed(() => {
  // Collect all distinct quota keys
  const keys = new Set()
  for (const a of activeAccounts.value) {
    for (const k of Object.keys(a.quota || {})) keys.add(k)
  }
  const result = {}
  for (const k of keys) {
    let totalEnt = 0, totalRem = 0, hasUnlimited = false, hasData = false
    for (const a of activeAccounts.value) {
      const q = a.quota?.[k]
      if (!q) continue
      hasData = true
      if (q.unlimited) { hasUnlimited = true; continue }
      totalEnt += q.entitlement || 0
      totalRem += q.remaining || 0
    }
    result[k] = {
      entitlement: totalEnt,
      remaining: totalRem,
      unlimited: hasUnlimited,
      percent_remaining: hasUnlimited ? 100 : (totalEnt > 0 ? Math.round(totalRem / totalEnt * 100) : 0),
      hasData,
    }
  }
  return result
})

// copilot-native models (not provider alias)
const providerModelSet = computed(() => {
  const s = new Set()
  for (const p of providers.value) {
    for (const m of p.models || []) s.add(m.model_alias)
  }
  return s
})
const copilotModels = computed(() =>
  (hubModels.value.chat || []).filter(m => !providerModelSet.value.has(m))
)

function quotaColor(pct) {
  if (pct == null) return 'rgba(255,255,255,0.3)'
  if (pct >= 60) return '#00e5a0'
  if (pct >= 25) return '#fbbf24'
  return '#fb7185'
}

function barBg(pct) {
  if (pct >= 60) return 'linear-gradient(90deg, #00e5a0cc, #00e5a0)'
  if (pct >= 25) return 'linear-gradient(90deg, #fbbf24cc, #fbbf24)'
  return 'linear-gradient(90deg, #fb7185cc, #fb7185)'
}

function fmtNum(n) {
  if (n == null) return '?'
  if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M'
  if (n >= 1e3) return (n / 1e3).toFixed(0) + 'k'
  return String(n)
}

// Toggle provider expand
function toggleProv(id) {
  expandedProviders.value[id] = !expandedProviders.value[id]
}

// Copy to clipboard
const copiedKey = ref('')
async function copyPin(text, key) {
  try { await copyText(text) } catch { /* ignore */ }
  copiedKey.value = key
  setTimeout(() => { copiedKey.value = '' }, 1500)
}

// Quota bar pct for provider model
function provModelPct(q) {
  const rem = q?.quota_remaining ?? q?.remaining ?? null
  const lim = q?.quota_limit ?? q?.limit ?? null
  if (rem === null || lim === null || lim === 0) return null
  return Math.round(rem / lim * 100)
}

// MiniMax time window helper: ms timestamps → "HH:MM-HH:MM (UTC+8)"
function fmtTimeWindow(startMs, endMs) {
  if (!startMs || !endMs) return null
  const toUtc8 = ms => {
    const d = new Date(ms + 8 * 3600 * 1000)
    return d.toISOString().slice(11, 16)
  }
  return `${toUtc8(startMs)}-${toUtc8(endMs)} (UTC+8)`
}

// MiniMax countdown: remains_ms → "X 小时 Y 分钟后重置"
function fmtCountdown(remainsMs) {
  if (!remainsMs && remainsMs !== 0) return null
  const totalMin = Math.max(0, Math.floor(remainsMs / 60000))
  const h = Math.floor(totalMin / 60)
  const m = totalMin % 60
  if (h === 0) return `${m} 分钟后重置`
  return `${h} 小时 ${m} 分钟后重置`
}

// Check if a provider has a global (MiniMax-style) quota
function hasGlobalQuota(prov) {
  return prov.quota && '' in prov.quota
}
</script>

<template>
  <div class="space-y-5 animate-fade-in">

    <!-- Header -->
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-lg font-semibold text-white/90">配额总览</h1>
        <p class="text-xs text-white/30 mt-0.5">Copilot 池 + 第三方供应商可用额度</p>
      </div>
      <button @click="load(true)" :disabled="loading||stale"
        class="flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-medium transition-all"
        style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);"
        :class="{'opacity-40 pointer-events-none': loading||stale}">
        <RefreshCw class="w-3.5 h-3.5" :class="(loading||stale) ? 'animate-spin' : ''" />{{ stale ? '更新中…' : '刷新' }}
      </button>
    </div>

    <!-- ── Copilot 池 ──────────────────────────────────────────────────────── -->
    <div class="rounded-2xl overflow-hidden"
      style="background:rgba(15,24,41,0.8); border:1px solid rgba(0,229,160,0.12);">

      <!-- Header row -->
      <button class="w-full flex items-center gap-4 px-6 py-5 text-left transition-colors hover:bg-white/[0.015]"
        @click="expandedCopilot = !expandedCopilot">
        <div class="w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0"
          style="background:rgba(0,229,160,0.1); border:1px solid rgba(0,229,160,0.2);">
          <Cpu class="w-5 h-5" style="color:#00e5a0;" />
        </div>
        <div class="flex-1 min-w-0">
          <div class="flex items-center gap-2 flex-wrap">
            <span class="text-base font-semibold text-white/90">Copilot 池</span>
            <span class="text-xs px-2 py-0.5 rounded-full font-medium"
              style="background:rgba(0,229,160,0.08); color:#00e5a0; border:1px solid rgba(0,229,160,0.15);">
              {{ activeAccounts.length }} 个活跃账号
            </span>
          </div>
          <!-- Mini quota summary -->
          <div v-if="copilotAggregate.premium_interactions" class="flex items-center gap-3 mt-1.5">
            <div class="flex-1 max-w-xs h-1 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.06);">
              <div class="h-full rounded-full transition-all"
                :style="{
                  width: copilotAggregate.premium_interactions.unlimited ? '100%' : `${copilotAggregate.premium_interactions.percent_remaining}%`,
                  background: copilotAggregate.premium_interactions.unlimited ? '#00e5a0' : barBg(copilotAggregate.premium_interactions.percent_remaining)
                }" />
            </div>
            <span class="text-xs font-mono" :style="{color: quotaColor(copilotAggregate.premium_interactions.percent_remaining)}">
              <template v-if="copilotAggregate.premium_interactions.unlimited">∞ 无限</template>
              <template v-else>
                {{ copilotAggregate.premium_interactions.remaining }} /
                {{ copilotAggregate.premium_interactions.entitlement }} 高级交互
              </template>
            </span>
          </div>
        </div>
        <ChevronDown class="w-4 h-4 text-white/25 flex-shrink-0 transition-transform"
          :class="expandedCopilot ? 'rotate-180' : ''" />
      </button>

      <!-- Expanded content -->
      <div v-if="expandedCopilot" style="border-top:1px solid rgba(255,255,255,0.05);">

        <!-- Aggregate quota bars -->
        <div class="px-6 py-4 space-y-3.5" style="border-bottom:1px solid rgba(255,255,255,0.04);">
          <p class="text-xs font-medium text-white/30 uppercase tracking-wider">聚合配额</p>
          <div v-for="(q, name) in copilotAggregate" :key="name" class="space-y-1.5">
            <div class="flex items-center justify-between">
              <span class="text-xs text-white/50">{{ QUOTA_LABELS[name] || name }}</span>
              <span v-if="q.unlimited" class="text-xs font-semibold" style="color:#00d4ff;">∞ 无限</span>
              <span v-else class="text-xs font-bold font-mono"
                :style="{color: quotaColor(q.percent_remaining)}">
                {{ q.remaining }} / {{ q.entitlement }}
                <span class="text-white/20 font-normal ml-1">({{ q.percent_remaining }}% 剩余)</span>
              </span>
            </div>
            <div class="h-1.5 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.05);">
              <div class="h-full rounded-full transition-all"
                :style="{
                  width: q.unlimited ? '100%' : `${q.percent_remaining}%`,
                  background: q.unlimited ? '#00d4ff' : barBg(q.percent_remaining)
                }" />
            </div>
          </div>
          <div v-if="!Object.keys(copilotAggregate).length" class="text-xs text-white/25 py-2">
            暂无配额数据，请等待账号数据加载
          </div>
        </div>

        <!-- Available models -->
        <div class="px-6 py-4">
          <p class="text-xs font-medium text-white/30 uppercase tracking-wider mb-3">可用模型（{{ copilotModels.length }}）</p>
          <div class="flex flex-wrap gap-2">
            <span v-for="m in copilotModels" :key="m"
              class="group relative flex items-center gap-1.5 text-xs font-mono px-2.5 py-1 rounded-lg cursor-default"
              style="background:rgba(0,229,160,0.05); border:1px solid rgba(0,229,160,0.1); color:rgba(255,255,255,0.5);"
              @mouseenter="showModelTip($event, m)"
              @mouseleave="hoveredModelId = null">
              <span :style="modelsInfo[m]?.vendor ? `border-left:2px solid ${vendorColor[modelsInfo[m].vendor] || 'rgba(255,255,255,0.2)'};padding-left:4px;margin-left:-2px;` : ''">{{ m }}</span>
              <span v-if="modelsInfo[m]?.context_window" class="ml-0.5 text-[9px] text-white/25 font-sans">{{ fmtTokens(modelsInfo[m].context_window) }}</span>
              <button @click.stop="copyPin(`${m}@Copilot`, `copilot_${m}`)"
                class="transition-opacity opacity-40 hover:opacity-100"
                :title="`复制: ${m}@Copilot`"
                style="color:rgba(0,229,160,0.8);">
                <Check v-if="copiedKey===`copilot_${m}`" class="w-3 h-3" style="color:#00e5a0;" />
                <Copy v-else class="w-3 h-3" />
              </button>
            </span>
            <div v-if="!copilotModels.length && loading" class="text-xs text-white/25">加载中…</div>
            <div v-else-if="!copilotModels.length" class="text-xs text-white/25">暂无模型数据</div>
          </div>

          <!-- Model tooltip -->
          <Teleport to="body">
            <Transition name="fade">
              <div v-if="hoveredModelId && modelsInfo[hoveredModelId]"
                :style="modelTooltipStyle"
                class="pointer-events-none w-48 rounded-xl p-3 shadow-xl"
                style="background:#0c1628;border:1px solid rgba(0,229,160,0.15);backdrop-filter:blur(16px);">
                <div class="flex items-center justify-between gap-2 mb-2">
                  <span class="text-[10px] text-white/40">{{ modelsInfo[hoveredModelId]?.name }}</span>
                  <span class="flex-shrink-0 text-[9px] px-1.5 py-0.5 rounded font-medium"
                    :style="`background:${vendorColor[modelsInfo[hoveredModelId]?.vendor] || '#888'}18;color:${vendorColor[modelsInfo[hoveredModelId]?.vendor] || '#888'};border:1px solid ${vendorColor[modelsInfo[hoveredModelId]?.vendor] || '#888'}30;`">
                    {{ modelsInfo[hoveredModelId]?.vendor }}
                  </span>
                </div>
                <div class="space-y-1">
                  <div class="flex justify-between text-[11px]">
                    <span class="text-white/30">上下文窗口</span>
                    <span class="font-mono font-semibold" style="color:#00d4ff;">{{ fmtTokens(modelsInfo[hoveredModelId]?.context_window) || '?' }}</span>
                  </div>
                  <div class="flex justify-between text-[11px]">
                    <span class="text-white/30">最大输出</span>
                    <span class="font-mono font-semibold" style="color:#00e5a0;">{{ fmtTokens(modelsInfo[hoveredModelId]?.max_output_tokens) || '?' }}</span>
                  </div>
                  <div class="flex justify-between text-[11px]">
                    <span class="text-white/30">最大提示词</span>
                    <span class="font-mono text-white/40">{{ fmtTokens(modelsInfo[hoveredModelId]?.max_prompt_tokens) || '?' }}</span>
                  </div>
                </div>
                <div v-if="modelsInfo[hoveredModelId]?.supports_vision || modelsInfo[hoveredModelId]?.supports_tools || modelsInfo[hoveredModelId]?.supports_reasoning"
                  class="flex items-center gap-2 mt-2 pt-2" style="border-top:1px solid rgba(255,255,255,0.06);">
                  <span v-if="modelsInfo[hoveredModelId]?.supports_vision" class="text-[10px] text-white/35">👁 视觉</span>
                  <span v-if="modelsInfo[hoveredModelId]?.supports_tools" class="text-[10px] text-white/35">🔧 工具</span>
                  <span v-if="modelsInfo[hoveredModelId]?.supports_reasoning" class="text-[10px] text-white/35">🧠 推理</span>
                </div>
              </div>
            </Transition>
          </Teleport>
        </div>
      </div>
    </div>

    <!-- Loading skeleton -->
    <div v-if="loading && !providers.length" class="space-y-3">
      <div v-for="i in 2" :key="i" class="rounded-2xl h-20 animate-pulse"
        style="background:rgba(15,24,41,0.5); border:1px solid rgba(255,255,255,0.04);" />
    </div>

    <!-- ── 第三方供应商 ────────────────────────────────────────────────────── -->
    <template v-if="providers.length">
      <div class="flex items-center gap-2 pt-1">
        <span class="text-xs font-medium text-white/25 uppercase tracking-wider">第三方供应商</span>
        <span class="text-xs px-2 py-0.5 rounded-full"
          style="background:rgba(139,92,246,0.08); color:#a78bfa; border:1px solid rgba(139,92,246,0.15);">
          {{ providers.length }} 个
        </span>
      </div>

      <div v-for="prov in providers" :key="prov.id"
        class="rounded-2xl overflow-hidden transition-all"
        style="background:rgba(15,24,41,0.8); border:1px solid rgba(139,92,246,0.12);">

        <!-- Provider header -->
        <button class="w-full flex items-center gap-4 px-6 py-4 text-left transition-colors hover:bg-white/[0.015]"
          @click="toggleProv(prov.id)">
          <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
            style="background:rgba(139,92,246,0.1); border:1px solid rgba(139,92,246,0.2);">
            <Globe class="w-4 h-4" style="color:#a78bfa;" />
          </div>
          <div class="flex-1 min-w-0">
            <div class="flex items-center gap-2 flex-wrap">
              <span class="text-sm font-semibold text-white/85">{{ prov.name }}</span>
              <span class="text-xs px-1.5 py-0.5 rounded-full"
                :style="prov.provider_type==='anthropic'
                  ? 'background:rgba(251,146,60,0.08); color:#fb923c; border:1px solid rgba(251,146,60,0.15);'
                  : 'background:rgba(0,212,255,0.06); color:#00d4ff; border:1px solid rgba(0,212,255,0.12);'">
                {{ prov.provider_type === 'anthropic' ? 'Anthropic' : 'OpenAI Compat' }}
              </span>
              <span class="text-xs text-white/25">{{ prov.models.length }} 个模型</span>
            </div>
            <!-- Quick quota summary: global quota takes priority -->
            <div v-if="prov.quota && Object.keys(prov.quota).length" class="flex items-center gap-2 mt-1">
              <template v-if="hasGlobalQuota(prov)">
                <div class="flex-1 max-w-xs h-1 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.06);">
                  <div class="h-full rounded-full"
                    :style="{width:`${Math.min(100, prov.quota[''].percent_used ?? 0)}%`, background:barBg(100 - (prov.quota[''].percent_used ?? 0))}" />
                </div>
                <span class="text-xs font-mono"
                  :style="{color: quotaColor(100 - (prov.quota[''].percent_used ?? 0))}">
                  {{ (prov.quota[''].percent_used ?? 0).toFixed(2) }}% 已使用
                </span>
              </template>
              <template v-else v-for="(q, mid) in prov.quota" :key="mid">
                <div v-if="provModelPct(q) !== null" class="flex items-center gap-1.5">
                  <div class="w-16 h-1 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.06);">
                    <div class="h-full rounded-full"
                      :style="{width:`${Math.min(100,provModelPct(q))}%`, background:barBg(provModelPct(q))}" />
                  </div>
                  <span class="text-xs font-mono" :style="{color:quotaColor(provModelPct(q))}">
                    {{ q.quota_remaining ?? q.remaining }}/{{ q.quota_limit ?? q.limit }}
                  </span>
                  <span class="text-xs text-white/20">{{ mid }}</span>
                </div>
              </template>
            </div>
          </div>
          <ChevronDown class="w-4 h-4 text-white/25 flex-shrink-0 transition-transform"
            :class="expandedProviders[prov.id] ? 'rotate-180' : ''" />
        </button>

        <!-- Expanded -->
        <div v-if="expandedProviders[prov.id]" style="border-top:1px solid rgba(255,255,255,0.04);">

          <!-- Quota bars (if any) -->
          <div v-if="prov.quota && Object.keys(prov.quota).length"
            class="px-6 py-4 space-y-3" style="border-bottom:1px solid rgba(255,255,255,0.04);">
            <p class="text-xs font-medium text-white/25 uppercase tracking-wider">配额状态</p>

            <!-- Global/MiniMax-style quota (key = "") -->
            <template v-if="hasGlobalQuota(prov)">
              <div class="rounded-xl p-4 space-y-3"
                style="background:rgba(139,92,246,0.05); border:1px solid rgba(139,92,246,0.1);">
                <!-- Time window + countdown -->
                <div class="flex items-center justify-between flex-wrap gap-2">
                  <span v-if="fmtTimeWindow(prov.quota[''].start_time_ms, prov.quota[''].end_time_ms)"
                    class="text-xs font-mono text-white/50">
                    ⏱ {{ fmtTimeWindow(prov.quota[''].start_time_ms, prov.quota[''].end_time_ms) }}
                  </span>
                  <span v-if="fmtCountdown(prov.quota[''].remains_ms)"
                    class="text-xs text-white/35">
                    {{ fmtCountdown(prov.quota[''].remains_ms) }}
                  </span>
                </div>
                <!-- Usage percent label -->
                <div class="flex items-center justify-between">
                  <span class="text-xs text-white/40">用量</span>
                  <span class="text-xs font-mono font-bold"
                    :style="{color: quotaColor(100 - (prov.quota[''].percent_used ?? 0))}">
                    {{ prov.quota[''].used ?? 0 }}
                    / {{ prov.quota[''].limit ?? prov.quota[''].quota_limit ?? 0 }}
                    <span class="font-normal text-white/30 ml-1">({{ (prov.quota[''].percent_used ?? 0).toFixed(2) }}% 已使用)</span>
                  </span>
                </div>
                <!-- Progress bar (used %) -->
                <div class="h-2 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.05);">
                  <div class="h-full rounded-full transition-all"
                    :style="{
                      width: `${Math.min(100, prov.quota[''].percent_used ?? 0)}%`,
                      background: barBg(100 - (prov.quota[''].percent_used ?? 0))
                    }" />
                </div>
              </div>
            </template>

            <!-- Per-model quota rows (skip "" global key AND skip all models when global exists) -->
            <template v-if="!hasGlobalQuota(prov)" v-for="(q, mid) in prov.quota" :key="mid">
              <div v-if="mid !== ''" class="space-y-1.5">
                <div class="flex items-center justify-between">
                  <span class="text-xs font-mono text-white/50">{{ mid }}</span>
                  <div class="flex items-center gap-2">
                    <span class="text-xs font-mono font-bold"
                      :style="{color: provModelPct(q)!==null ? quotaColor(provModelPct(q)) : 'rgba(255,255,255,0.3)'}">
                      {{ q.quota_remaining ?? q.remaining ?? '?' }} / {{ q.quota_limit ?? q.limit ?? '?' }}
                    </span>
                    <span v-if="q.quota_reset_at || q.reset_at"
                      class="text-xs text-white/20 tabular-nums">
                      ↻ {{ (q.quota_reset_at || q.reset_at || '').replace('T',' ').replace('Z','') }}
                    </span>
                  </div>
                </div>
                <div v-if="provModelPct(q) !== null"
                  class="h-1.5 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.05);">
                  <div class="h-full rounded-full transition-all"
                    :style="{width:`${Math.min(100,provModelPct(q))}%`, background:barBg(provModelPct(q))}" />
                </div>
              </div>
            </template>
          </div>
          <div v-else-if="prov.quota !== undefined" class="px-6 py-3"
            style="border-bottom:1px solid rgba(255,255,255,0.04);">
            <p class="text-xs text-white/25 flex items-center gap-1.5">
              <AlertCircle class="w-3.5 h-3.5" />暂无配额数据，请在管理面板刷新配额
            </p>
          </div>

          <!-- Models -->
          <div class="px-6 py-4">
            <p class="text-xs font-medium text-white/25 uppercase tracking-wider mb-3">可用模型</p>
            <div class="flex flex-wrap gap-2">
              <div v-for="m in prov.models" :key="m.model_alias"
                class="flex items-center gap-2 px-3 py-1.5 rounded-xl group cursor-default"
                style="background:rgba(139,92,246,0.05); border:1px solid rgba(139,92,246,0.1);">
                <!-- quota dot color: use global quota if available -->
                <span class="w-1.5 h-1.5 rounded-full flex-shrink-0"
                  :style="{background: (() => {
                    if (hasGlobalQuota(prov)) {
                      const pct = 100 - Math.round(prov.quota[''].percent_used ?? 0)
                      return pct > 20 ? '#00e5a0' : pct > 0 ? '#fbbf24' : '#fb7185'
                    }
                    const q = prov.quota?.[m.model_id]
                    const pct = provModelPct(q)
                    if (pct === null) return 'rgba(139,92,246,0.5)'
                    return pct > 20 ? '#00e5a0' : pct > 0 ? '#fbbf24' : '#fb7185'
                  })()} " />
                <span class="text-xs font-mono text-white/60">{{ m.model_alias }}</span>
                <!-- quota count if available -->
                <span v-if="prov.quota?.[m.model_id] && provModelPct(prov.quota[m.model_id]) !== null"
                  class="text-xs font-mono tabular-nums"
                  :style="{color: quotaColor(provModelPct(prov.quota[m.model_id]))}">
                  {{ prov.quota[m.model_id].quota_remaining ?? prov.quota[m.model_id].remaining }}/{{ prov.quota[m.model_id].quota_limit ?? prov.quota[m.model_id].limit }}
                </span>
                <span v-if="m.is_public" class="text-xs px-1.5 py-0.5 rounded-full"
                  style="background:rgba(251,191,36,0.08); color:#fbbf24; border:1px solid rgba(251,191,36,0.15);">公共</span>
                <!-- Copy pinned model@provider format -->
                <button @click="copyPin(`${m.model_alias}@${prov.name}`, `q_${prov.id}_${m.model_alias}`)"
                  class="transition-opacity ml-auto p-0.5 rounded opacity-40 hover:opacity-100"
                  :title="`复制: ${m.model_alias}@${prov.name}`"
                  style="color:rgba(139,92,246,0.8);">
                  <Check v-if="copiedKey===`q_${prov.id}_${m.model_alias}`" class="w-3 h-3" style="color:#00e5a0;" />
                  <Copy v-else class="w-3 h-3" />
                </button>
              </div>
              <div v-if="!prov.models.length" class="text-xs text-white/25 py-1">暂无可用模型</div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <div v-else-if="!loading" class="rounded-2xl px-6 py-8 text-center text-sm text-white/25"
      style="background:rgba(15,24,41,0.5); border:1px solid rgba(255,255,255,0.04);">
      暂无第三方供应商
    </div>

  </div>
</template>
