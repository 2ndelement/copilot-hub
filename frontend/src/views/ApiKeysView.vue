<script setup>
import { ref, onMounted, computed } from 'vue'
import { Key, Plus, RefreshCw, Copy, CheckCircle2, Eye, EyeOff, RotateCcw, Trash2, AlertTriangle, Clock, Shield, PowerOff, Power, BarChart2, ChevronDown, ChevronUp, UserPlus, Cpu } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import { useAuthStore } from '@/stores/auth.js'
import { useToast } from '@/composables/useToast.js'
import { useConfirm } from '@/composables/useConfirm.js'
import { copyText } from '@/composables/useClipboard.js'
import dayjs from 'dayjs'

const auth = useAuthStore()
const { success, error: toastError } = useToast()
const { confirm } = useConfirm()
const myKeys = ref([])
const loading = ref(false)
const newRawKey = ref('')
const newKeyCopied = ref(false)
const showForm = ref(false)
const hasGithubAccount = ref(true)   // default true, checked on mount
const creating = ref(false)
const createError = ref('')
const formName = ref('')
const formDays = ref(0)

// Models
const availableModels = ref([])
const copiedModel = ref('')

async function loadModels() {
  try {
    const r = await api.getModelsInfo()
    const all = r.data?.models || []
    // Chat models only; if no GitHub account, show only public ext models
    availableModels.value = all
      .filter(m => m.type === 'chat')
      .filter(m => hasGithubAccount.value || m.is_public)
      .map(m => m.id)
  } catch { /* ignore */ }
}

async function copyModel(id) {
  try {
    await copyText(id)
    copiedModel.value = id
    success('已复制模型 ID')
    setTimeout(() => { copiedModel.value = '' }, 2000)
  } catch { toastError('复制失败') }
}

// Per-key stats
const keyStats = ref({})       // { [keyId]: { total_calls, total_tokens, daily: [] } }
const statsLoading = ref({})   // { [keyId]: bool }
const expandedStats = ref({})  // { [keyId]: bool }

async function loadMyKeys() {
  loading.value = true
  try { const r = await api.listMyKeys(); myKeys.value = r.data }
  catch (e) { console.error(e) } finally { loading.value = false }
}

async function loadKeyStats(keyId) {
  if (statsLoading.value[keyId]) return
  statsLoading.value[keyId] = true
  try {
    const r = await api.getKeyStats(keyId, 14)
    keyStats.value[keyId] = r.data
  } catch (e) { console.error(e) }
  finally { statsLoading.value[keyId] = false }
}

async function toggleStats(keyId) {
  const nowExpanded = !expandedStats.value[keyId]
  expandedStats.value[keyId] = nowExpanded
  if (nowExpanded && !keyStats.value[keyId]) {
    await loadKeyStats(keyId)
  }
}

async function createKey() {
  creating.value = true; createError.value = ''
  try {
    const r = await api.createApiKey({ name: formName.value || null, expire_days: Number(formDays.value) || 0 })
    newRawKey.value = r.data.api_key
    formName.value = ''; formDays.value = 0; showForm.value = false
    await loadMyKeys()
    success('API Key 创建成功')
  } catch (e) { createError.value = e?.response?.data?.detail || '创建失败' }
  finally { creating.value = false }
}

const resettingId = ref(null)
const resetResults = ref({})
const showResetKey = ref({})
const resetCopied = ref({})
const copiedUrl = ref(false)
const copiedCode = ref(false)

async function copyBaseUrl() {
  await copyText(`${baseUrl.value}/v1`)
  copiedUrl.value = true; success('已复制'); setTimeout(() => { copiedUrl.value = false }, 2000)
}
const pythonCode = computed(() => `from openai import OpenAI
client = OpenAI(
    base_url="${baseUrl.value}/v1",
    api_key="lab-sk-...",
)`)
async function copyCode() {
  await copyText(pythonCode.value)
  copiedCode.value = true; success('已复制'); setTimeout(() => { copiedCode.value = false }, 2000)
}

async function resetKey(keyId) {
  if (!await confirm('重置后旧 key 立即失效，继续？', { title: '重置 API Key', okText: '确认重置', type: 'danger' })) return
  resettingId.value = keyId
  try {
    const r = await api.resetKey(keyId)
    resetResults.value[keyId] = r.data.api_key
    showResetKey.value[keyId] = false
    await loadMyKeys()
    success('Key 已重置')
  } catch (e) { toastError(e?.response?.data?.detail || '重置失败') }
  finally { resettingId.value = null }
}

const disablingId = ref(null)
async function disableKey(keyId) {
  if (!await confirm('禁用后此 key 无法使用，继续？', { title: '禁用 API Key', okText: '确认禁用', type: 'danger' })) return
  disablingId.value = keyId
  try { await api.disableKey(keyId); await loadMyKeys(); success('Key 已禁用') }
  catch (e) { toastError(e?.response?.data?.detail || '操作失败') }
  finally { disablingId.value = null }
}

const enablingId = ref(null)
async function enableKey(keyId) {
  enablingId.value = keyId
  try { await api.enableKey(keyId); await loadMyKeys(); success('Key 已启用') }
  catch (e) { toastError(e?.response?.data?.detail || '操作失败') }
  finally { enablingId.value = null }
}

const deletingId = ref(null)
async function deleteKey(keyId) {
  if (!await confirm('永久删除此 key，不可恢复，继续？', { title: '删除 API Key', okText: '确认删除', type: 'danger' })) return
  deletingId.value = keyId
  try { await api.deleteKey(keyId); await loadMyKeys(); success('Key 已删除') }
  catch (e) { toastError(e?.response?.data?.detail || '删除失败') }
  finally { deletingId.value = null }
}

async function doCopy(text) {
  try { await copyText(text); success('已复制到剪贴板') }
  catch { toastError('复制失败，请手动复制') }
}

async function copyNewKey() {
  try { await copyText(newRawKey.value); newKeyCopied.value = true; success('已复制到剪贴板'); setTimeout(() => { newKeyCopied.value = false }, 2000) }
  catch { toastError('复制失败，请手动复制') }
}

async function copyResetKey(keyId) {
  try { await copyText(resetResults.value[keyId]); resetCopied.value[keyId] = true; success('已复制到剪贴板'); setTimeout(() => { resetCopied.value[keyId] = false }, 2000) }
  catch { toastError('复制失败，请手动复制') }
}

function fmtExp(ts) { return ts ? dayjs.unix(ts).format('YYYY-MM-DD') : '永久' }
function isExpired(ts) { return ts && ts < Date.now()/1000 }
function keyStatus(k) {
  if (!k.is_active) return { label:'已禁用', cls:'badge-disabled' }
  if (isExpired(k.expires_at)) return { label:'已过期', cls:'badge-expired' }
  return { label:'有效', cls:'badge-valid' }
}

function fmtNum(n) {
  if (!n) return '0'
  if (n >= 1000000) return (n/1000000).toFixed(1) + 'M'
  if (n >= 1000) return (n/1000).toFixed(1) + 'K'
  return String(n)
}

// Build last 14 days array with fill-in for missing dates
function buildDailyChart(daily) {
  const map = {}
  for (const d of (daily || [])) map[d.date] = d
  const result = []
  for (let i = 13; i >= 0; i--) {
    const date = dayjs().subtract(i, 'day').format('YYYY-MM-DD')
    result.push(map[date] || { date, requests: 0, tokens: 0 })
  }
  return result
}

const baseUrl = computed(() => window.location.origin)
onMounted(async () => {
  await loadMyKeys()
  try {
    const r = await api.getAccountStatus()
    hasGithubAccount.value = r.data.has_github_account
  } catch { /* ignore */ }
  await loadModels()
})
</script>

<template>
  <div class="space-y-6 animate-fade-in min-w-0 overflow-x-hidden">
    <!-- Header -->
    <div class="flex items-center justify-between gap-3">
      <div class="min-w-0">
        <h1 class="text-2xl lg:text-3xl font-bold text-white tracking-tight">API Keys</h1>
        <p class="text-white/30 text-sm mt-1">管理你的接口访问凭证</p>
      </div>
      <div class="flex items-center gap-2 flex-shrink-0">
        <button @click="loadMyKeys"
          class="flex items-center gap-1.5 sm:gap-2.5 px-3 sm:px-5 py-2 sm:py-2.5 rounded-xl text-sm font-medium btn-hover-effect"
          style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.5);"
          :class="{'opacity-40 pointer-events-none':loading}">
          <RefreshCw class="w-4 h-4" :class="{'animate-spin':loading}" /><span class="hidden sm:inline">刷新</span>
        </button>
        <button @click="showForm=!showForm"
          class="flex items-center gap-1.5 sm:gap-2.5 px-3 sm:px-5 py-2 sm:py-2.5 rounded-xl text-sm font-bold btn-hover-effect active-press"
          style="background:linear-gradient(135deg, #0077aa, #00d4ff); color:#070b14;">
          <Plus class="w-4 h-4" /><span class="hidden sm:inline">新建 Key</span><span class="sm:hidden">新建</span>
        </button>
      </div>
    </div>

    <!-- ⚠️ No GitHub account warning -->
    <div v-if="!hasGithubAccount"
      class="flex flex-col sm:flex-row sm:items-start gap-3 sm:gap-4 rounded-2xl p-4 sm:p-5 border"
      style="background:linear-gradient(135deg,rgba(255,160,0,0.08),rgba(255,100,0,0.06));border-color:rgba(255,160,0,0.25);">
      <div class="flex items-start gap-3 sm:gap-4 flex-1 min-w-0">
        <div class="shrink-0 w-9 h-9 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center"
          style="background:rgba(255,160,0,0.15);">
          <AlertTriangle class="w-4 h-4 sm:w-5 sm:h-5" style="color:#ffaa00;" />
        </div>
        <div class="flex-1 min-w-0">
          <p class="font-semibold text-sm mb-1" style="color:#ffcc44;">需要先添加 GitHub Copilot 账号</p>
          <p class="text-xs leading-relaxed" style="color:rgba(255,200,100,0.7);">
            您还没有向账号池贡献任何 GitHub Copilot 账号。<strong style="color:#ffcc44;">未添加账号前 API Key 只能调用公共接口（下方标注为「公开」的第三方模型）。</strong>
            请先前往「我的账号」，通过 GitHub 设备授权流程添加您的 Copilot 账号，授权完成后即可使用全部模型。
          </p>
        </div>
      </div>
      <router-link to="/accounts"
        class="flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-xs font-bold btn-hover-effect active-press whitespace-nowrap w-full sm:w-auto flex-shrink-0"
        style="background:linear-gradient(135deg,#ffaa00,#ff6600);color:#0a0a0a;">
        <UserPlus class="w-3.5 h-3.5" />去添加账号
      </router-link>
    </div>

    <!-- Create form -->
    <Transition name="expand">
      <div v-if="showForm" class="rounded-2xl p-6 space-y-5"
        style="background:rgba(15,24,41,0.9); border:1px solid rgba(0,212,255,0.2); box-shadow:0 0 24px rgba(0,212,255,0.06);">
        <p class="text-sm font-semibold text-white/80">创建新 API Key</p>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div class="space-y-2">
            <label class="text-xs text-white/30 font-medium uppercase tracking-widest">备注名（可选）</label>
            <input v-model="formName" type="text" placeholder="e.g. 工作机"
              class="input-dark w-full px-4 py-3 rounded-xl text-sm" />
          </div>
          <div class="space-y-2">
            <label class="text-xs text-white/30 font-medium uppercase tracking-widest">有效期天数（0=永久）</label>
            <input v-model="formDays" type="number" min="0" placeholder="0"
              class="input-dark w-full px-4 py-3 rounded-xl text-sm" />
          </div>
        </div>
        <div v-if="createError" class="flex items-center gap-2.5 text-sm rounded-xl px-4 py-3"
          style="background:rgba(251,113,133,0.08); color:#fb7185; border:1px solid rgba(251,113,133,0.2);">
          <AlertTriangle class="w-4 h-4" />{{ createError }}
        </div>
        <div class="flex gap-3">
          <button @click="createKey" :disabled="creating"
            class="flex items-center gap-2.5 px-5 py-2.5 rounded-xl text-sm font-bold btn-hover-effect active-press disabled:opacity-50"
            style="background:linear-gradient(135deg, #0077aa, #00d4ff); color:#070b14;">
            <RefreshCw v-if="creating" class="w-4 h-4 animate-spin" />
            <Plus v-else class="w-4 h-4" />
            {{ creating ? '创建中…' : '创建' }}
          </button>
          <button @click="showForm=false; createError=''"
            class="px-5 py-2.5 rounded-xl text-sm font-medium btn-hover-effect"
            style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);">
            取消
          </button>
        </div>
      </div>
    </Transition>

    <!-- New key reveal -->
    <Transition name="expand">
      <div v-if="newRawKey" class="rounded-2xl p-6 space-y-4"
        style="background:rgba(0,229,160,0.06); border:1px solid rgba(0,229,160,0.2); box-shadow:0 0 24px rgba(0,229,160,0.08);">
        <div class="flex items-center gap-3">
          <CheckCircle2 class="w-5 h-5 flex-shrink-0" style="color:#00e5a0;" />
          <span class="text-sm font-semibold" style="color:#00e5a0;">Key 已生成 — 仅展示一次，请立即保存！</span>
          <button class="ml-auto text-white/20 hover:text-white/60 transition-colors text-xl leading-none"
            @click="newRawKey=''">×</button>
        </div>
        <div class="flex items-center gap-3 rounded-xl px-4 py-3.5 code-dark">
          <code class="flex-1 text-sm break-all select-all text-[#00d4ff]">{{ newRawKey }}</code>
          <button class="flex-shrink-0 p-2 rounded-lg transition-all btn-hover-effect"
            style="color:rgba(0,229,160,0.5);"
            @click="copyNewKey">
            <CheckCircle2 v-if="newKeyCopied" class="w-4 h-4 text-glow" style="color:#00e5a0;" />
            <Copy v-else class="w-4 h-4" />
          </button>
        </div>
        <p class="text-xs text-white/30">
          使用方式：<code class="font-mono" style="color:#00d4ff;">Authorization: Bearer &lt;key&gt;</code>
        </p>
      </div>
    </Transition>

    <!-- Keys list -->
    <div class="rounded-2xl overflow-hidden"
      style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">

      <div class="px-4 sm:px-6 py-3 sm:py-4 flex items-center gap-2.5"
        style="border-bottom:1px solid rgba(255,255,255,0.05);">
        <Key class="w-4 h-4 text-white/30" />
        <span class="text-sm font-semibold text-white/60">我的 API Keys</span>
        <span class="ml-auto text-xs text-white/20 font-mono">{{ auth.username }}</span>
      </div>

      <div v-if="loading && !myKeys.length" class="py-12 text-center text-white/25 text-sm">加载中…</div>

      <div v-else-if="!myKeys.length" class="py-16 text-center">
        <Shield class="w-12 h-12 mx-auto mb-4 text-white/10" />
        <p class="text-white/25 text-sm">还没有 API Key，点击「新建 Key」开始使用</p>
      </div>

      <ul v-else class="divide-y divide-white/[0.04]">
        <li v-for="k in myKeys" :key="k.id" class="transition-colors"
          :class="!k.is_active ? 'opacity-60' : ''"
          @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.015)'"
          @mouseout="$event.currentTarget.style.background=''">

          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-2.5">
            <!-- Row 1: key prefix + action buttons always in same row -->
            <div class="flex items-center justify-between gap-2 min-w-0">
              <code class="text-sm font-mono px-3 py-1.5 rounded-lg min-w-0 break-all flex-1" style="background:rgba(0,212,255,0.08); color:#00d4ff; border:1px solid rgba(0,212,255,0.15);">{{ k.key_prefix }}…</code>

              <!-- Action buttons -->
              <div class="flex items-center gap-1 flex-shrink-0">
                <!-- Reset -->
                <button @click="resetKey(k.id)"
                  class="icon-btn"
                  :class="{'opacity-40 pointer-events-none': resettingId===k.id}"
                  title="重置 Key（生成新值）"
                  @mouseover="$event.currentTarget.style.color='#00d4ff'; $event.currentTarget.style.background='rgba(0,212,255,0.1)'"
                  @mouseout="$event.currentTarget.style.color=''; $event.currentTarget.style.background=''">
                  <RefreshCw class="w-4 h-4" :class="{'animate-spin': resettingId===k.id}" />
                </button>

                <!-- Disable (active only) -->
                <button v-if="k.is_active" @click="disableKey(k.id)"
                  class="icon-btn"
                  :class="{'opacity-40 pointer-events-none': disablingId===k.id}"
                  title="停用 Key"
                  @mouseover="$event.currentTarget.style.color='#fbbf24'; $event.currentTarget.style.background='rgba(251,191,36,0.1)'"
                  @mouseout="$event.currentTarget.style.color=''; $event.currentTarget.style.background=''">
                  <PowerOff class="w-4 h-4" :class="{'animate-pulse': disablingId===k.id}" />
                </button>

                <!-- Enable (inactive only) -->
                <button v-if="!k.is_active" @click="enableKey(k.id)"
                  class="icon-btn"
                  :class="{'opacity-40 pointer-events-none': enablingId===k.id}"
                  title="启用 Key"
                  @mouseover="$event.currentTarget.style.color='#00e5a0'; $event.currentTarget.style.background='rgba(0,229,160,0.1)'"
                  @mouseout="$event.currentTarget.style.color=''; $event.currentTarget.style.background=''">
                  <Power class="w-4 h-4" />
                </button>

                <!-- Delete (inactive only) -->
                <button v-if="!k.is_active" @click="deleteKey(k.id)"
                  class="icon-btn"
                  :class="{'opacity-40 pointer-events-none': deletingId===k.id}"
                  title="永久删除"
                  @mouseover="$event.currentTarget.style.color='#fb7185'; $event.currentTarget.style.background='rgba(251,113,133,0.1)'"
                  @mouseout="$event.currentTarget.style.color=''; $event.currentTarget.style.background=''">
                  <Trash2 class="w-4 h-4" />
                </button>

                <!-- Usage toggle -->
                <button @click="toggleStats(k.id)"
                  class="icon-btn"
                  :title="expandedStats[k.id] ? '收起用量' : '查看用量'"
                  @mouseover="$event.currentTarget.style.color='#a78bfa'; $event.currentTarget.style.background='rgba(167,139,250,0.1)'"
                  @mouseout="$event.currentTarget.style.color=''; $event.currentTarget.style.background=''">
                  <BarChart2 v-if="!expandedStats[k.id]" class="w-4 h-4" />
                  <ChevronUp v-else class="w-4 h-4" style="color:#a78bfa;" />
                </button>
              </div>
            </div>

            <!-- Row 2: badge + name -->
            <div class="flex items-center gap-2 flex-wrap">
              <span :class="['text-xs px-2.5 py-1 rounded-full font-semibold', keyStatus(k).cls]">{{ keyStatus(k).label }}</span>
              <span v-if="k.name" class="text-sm text-white/30 font-mono truncate">{{ k.name }}</span>
            </div>

            <!-- Row 3: time info -->
            <div class="flex flex-wrap gap-3 sm:gap-5 text-xs text-white/25">
              <span class="flex items-center gap-1.5"><Clock class="w-3.5 h-3.5" />{{ fmtExp(k.expires_at) }}</span>
              <span v-if="k.last_used_at">最后: {{ dayjs.unix(k.last_used_at).format('MM-DD HH:mm') }}</span>
              <span>创建: {{ dayjs.unix(k.created_at).format('MM-DD') }}</span>
            </div>

            <!-- Reset result -->
            <div v-if="resetResults[k.id]" class="flex items-center gap-2.5 rounded-xl px-4 py-3 code-dark">
              <span class="text-xs font-semibold flex-shrink-0" style="color:#fbbf24;">新 Key：</span>
              <code class="flex-1 text-sm font-mono text-[#00d4ff] break-all transition-all"
                :class="showResetKey[k.id] ? '' : 'blur-sm select-none'">{{ resetResults[k.id] }}</code>
              <button class="p-1.5 transition-colors text-white/30 hover:text-white/70 btn-hover-effect"
                @click="showResetKey[k.id]=!showResetKey[k.id]">
                <EyeOff v-if="showResetKey[k.id]" class="w-4 h-4" />
                <Eye v-else class="w-4 h-4" />
              </button>
              <button class="p-1.5 transition-colors text-white/30 hover:text-white/70 btn-hover-effect"
                @click="copyResetKey(k.id)">
                <CheckCircle2 v-if="resetCopied[k.id]" class="w-4 h-4" style="color:#00e5a0;" />
                <Copy v-else class="w-4 h-4" />
              </button>
            </div>

            <!-- Usage stats panel -->
            <Transition name="stats-expand">
              <div v-if="expandedStats[k.id]" class="rounded-xl overflow-hidden"
                style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.06);">
                <div v-if="statsLoading[k.id]" class="py-6 text-center text-white/25 text-xs">加载用量中…</div>
                <div v-else-if="keyStats[k.id]" class="p-4 space-y-4">
                  <!-- Summary row -->
                  <div class="flex items-center gap-6">
                    <div class="text-center">
                      <div class="text-lg font-bold font-mono" style="color:#00d4ff;">{{ fmtNum(keyStats[k.id].total_calls) }}</div>
                      <div class="text-xs text-white/30 mt-0.5">总请求数</div>
                    </div>
                    <div class="w-px h-8 bg-white/10"></div>
                    <div class="text-center">
                      <div class="text-lg font-bold font-mono" style="color:#a78bfa;">{{ fmtNum(keyStats[k.id].total_tokens) }}</div>
                      <div class="text-xs text-white/30 mt-0.5">总 Token 数</div>
                    </div>
                    <div class="ml-auto text-xs text-white/20">近 14 天</div>
                  </div>

                  <!-- Daily bar chart -->
                  <div v-if="buildDailyChart(keyStats[k.id].daily).some(d => d.requests > 0)"
                    class="space-y-2">
                    <div class="text-xs text-white/25 font-medium">每日请求量</div>
                    <div class="flex items-end gap-1 h-16">
                      <template v-for="d in buildDailyChart(keyStats[k.id].daily)" :key="d.date">
                        <div class="flex-1 flex flex-col items-center gap-1 group relative">
                          <div class="w-full rounded-sm transition-all duration-300 bar-segment"
                            :style="{
                              height: d.requests > 0
                                ? Math.max(4, Math.round(d.requests / Math.max(...buildDailyChart(keyStats[k.id].daily).map(x => x.requests)) * 48)) + 'px'
                                : '2px',
                              background: d.requests > 0 ? 'rgba(0,212,255,0.6)' : 'rgba(255,255,255,0.06)'
                            }">
                          </div>
                          <!-- Tooltip -->
                          <div class="absolute bottom-full mb-1 left-1/2 -translate-x-1/2 hidden group-hover:flex flex-col items-center pointer-events-none z-10">
                            <div class="rounded-lg px-2 py-1.5 text-xs whitespace-nowrap"
                              style="background:rgba(15,24,41,0.95); border:1px solid rgba(255,255,255,0.12); color:rgba(255,255,255,0.8);">
                              {{ d.date.slice(5) }}<br/>{{ d.requests }} 次 · {{ fmtNum(d.tokens) }} tok
                            </div>
                            <div class="w-1.5 h-1.5 rotate-45 -mt-1" style="background:rgba(15,24,41,0.95); border-right:1px solid rgba(255,255,255,0.12); border-bottom:1px solid rgba(255,255,255,0.12);"></div>
                          </div>
                        </div>
                      </template>
                    </div>
                    <!-- Date labels -->
                    <div class="flex gap-1 text-[9px] text-white/15">
                      <template v-for="d in buildDailyChart(keyStats[k.id].daily)" :key="d.date">
                        <div class="flex-1 text-center overflow-hidden">{{ d.date.slice(8) }}</div>
                      </template>
                    </div>
                  </div>
                  <div v-else class="text-center text-xs text-white/20 py-2">近 14 天暂无请求记录</div>
                </div>
              </div>
            </Transition>
          </div>
        </li>
      </ul>
    </div>

    <!-- Available models -->
    <div v-if="availableModels.length" class="rounded-2xl overflow-hidden"
      style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
      <div class="px-4 sm:px-6 py-3 sm:py-4 flex items-center gap-2.5"
        style="border-bottom:1px solid rgba(255,255,255,0.05);">
        <Cpu class="w-4 h-4 text-white/30" />
        <span class="text-sm font-semibold text-white/60">可用模型</span>
        <span class="ml-auto text-xs text-white/20">{{ availableModels.length }} 个 · 点击复制 ID</span>
      </div>
      <div class="p-4 sm:p-5 flex flex-wrap gap-2">
        <button
          v-for="m in availableModels"
          :key="m"
          @click="copyModel(m)"
          class="model-chip group flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-mono transition-all"
          :class="copiedModel === m ? 'model-chip--copied' : ''">
          <CheckCircle2 v-if="copiedModel === m" class="w-3 h-3 flex-shrink-0" />
          <Copy v-else class="w-3 h-3 flex-shrink-0 opacity-0 group-hover:opacity-60 transition-opacity" />
          {{ m }}
        </button>
      </div>
    </div>

    <!-- Quick start -->
    <div class="rounded-2xl p-4 sm:p-6 space-y-4 sm:space-y-5 min-w-0 overflow-hidden" style="background:#080d18; border:1px solid rgba(255,255,255,0.06);">
      <div class="flex items-center gap-3.5 min-w-0">
        <div class="w-9 h-9 rounded-xl flex-shrink-0 flex items-center justify-center" style="background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2);">
          <Key class="w-4.5 h-4.5" style="color:#00d4ff;" />
        </div>
        <p class="text-sm font-semibold text-white/70">快速接入</p>
        <router-link to="/api-docs" class="ml-auto text-sm transition-colors flex-shrink-0" style="color:#00d4ff;"
          @mouseover="$event.currentTarget.style.opacity='0.7'" @mouseout="$event.currentTarget.style.opacity='1'">
          完整文档 →
        </router-link>
      </div>
      <div class="space-y-3">
        <div class="rounded-xl px-4 sm:px-5 py-3 sm:py-4 min-w-0 overflow-hidden" style="background:rgba(0,0,0,0.3); border:1px solid rgba(255,255,255,0.06);">
          <div class="flex items-center justify-between gap-2 mb-2">
            <p class="text-xs text-white/20 uppercase tracking-widest">Base URL</p>
            <button @click="copyBaseUrl" class="p-1.5 rounded-lg transition-colors text-white/25 hover:text-white/60 flex-shrink-0" style="hover:background:rgba(255,255,255,0.06);">
              <CheckCircle2 v-if="copiedUrl" class="w-3.5 h-3.5" style="color:#00e5a0;" />
              <Copy v-else class="w-3.5 h-3.5" />
            </button>
          </div>
          <code class="text-xs sm:text-sm font-mono break-all" style="color:#00e5a0;">{{ baseUrl }}/v1</code>
        </div>
        <div class="rounded-xl px-4 sm:px-5 py-3 sm:py-4 min-w-0 overflow-hidden" style="background:rgba(0,0,0,0.3); border:1px solid rgba(255,255,255,0.06);">
          <div class="flex items-center justify-between gap-2 mb-3">
            <p class="text-xs text-white/20 uppercase tracking-widest">Python</p>
            <button @click="copyCode" class="p-1.5 rounded-lg transition-colors text-white/25 hover:text-white/60 flex-shrink-0">
              <CheckCircle2 v-if="copiedCode" class="w-3.5 h-3.5" style="color:#00e5a0;" />
              <Copy v-else class="w-3.5 h-3.5" />
            </button>
          </div>
          <pre class="text-xs sm:text-sm font-mono leading-relaxed overflow-x-auto w-full" style="color:#8ba3c7;">from openai import OpenAI
client = OpenAI(
    base_url="{{ baseUrl }}/v1",
    api_key="lab-sk-...",
)</pre>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.expand-enter-active, .expand-leave-active { transition: all 0.2s ease; overflow: hidden; }
.expand-enter-from, .expand-leave-to { opacity: 0; transform: translateY(-6px); max-height: 0; }
.expand-enter-to, .expand-leave-from { max-height: 300px; }

.stats-expand-enter-active, .stats-expand-leave-active { transition: all 0.25s ease; overflow: hidden; }
.stats-expand-enter-from, .stats-expand-leave-to { opacity: 0; max-height: 0; }
.stats-expand-enter-to, .stats-expand-leave-from { max-height: 300px; }

.model-chip {
  background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.08);
  color: rgba(255,255,255,0.45);
  cursor: pointer;
}
.model-chip:hover {
  background: rgba(0,212,255,0.07);
  border-color: rgba(0,212,255,0.25);
  color: #00d4ff;
  transform: translateY(-1px);
}
.model-chip:active { transform: scale(0.97); }
.model-chip--copied {
  background: rgba(0,229,160,0.1) !important;
  border-color: rgba(0,229,160,0.35) !important;
  color: #00e5a0 !important;
}

.icon-btn {
  padding: 0.5rem;
  border-radius: 0.625rem;
  transition: all 0.15s ease;
  color: rgba(255,255,255,0.2);
  cursor: pointer;
}
.icon-btn:hover { transform: scale(1.1); }
.icon-btn:active { transform: scale(0.95); }

.bar-segment:hover { filter: brightness(1.4); }
</style>
