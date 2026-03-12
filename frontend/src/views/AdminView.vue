<script setup>
import { ref, onMounted, onUnmounted, nextTick } from 'vue'
import { Users, Key, Zap, Trash2, Shield, ShieldOff, RefreshCw, Search, Pencil, X, Check, PowerOff, RotateCcw, Settings, ScrollText, ChevronDown, Filter, Globe, Plus, ChevronRight, Loader2, Database, Download, UploadCloud, Clock, AlertTriangle, Copy } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import { useAuthStore } from '@/stores/auth.js'
import { useToast } from '@/composables/useToast.js'
import { useConfirm } from '@/composables/useConfirm.js'
import dayjs from 'dayjs'

const auth = useAuthStore()
const { success, error: toastError } = useToast()
const { confirm } = useConfirm()
const activeTab = ref('users')
const users = ref([])
const keys = ref([])
const accounts = ref([])
const loading = ref(false)
const search = ref('')

// ── 复制工具 ──────────────────────────────────────────────────────────────────
const copiedKey = ref('')
async function copyToClipboard(text, key) {
  try { await navigator.clipboard.writeText(text) } catch { /* ignore */ }
  copiedKey.value = key
  setTimeout(() => { copiedKey.value = '' }, 1500)
}

// Edit user modal state
const editUser = ref(null) // { id, username, display_name, password }
const editLoading = ref(false)

async function loadAll() {
  loading.value = true
  try {
    const [u, k, a] = await Promise.all([
      api.adminListUsers(), api.adminListKeys(), api.adminListAccounts()
    ])
    users.value = u.data; keys.value = k.data; accounts.value = a.data
  } catch (e) { console.error(e) } finally { loading.value = false }
}

async function toggleAdmin(userId, currentIsAdmin) {
  if (!await confirm(currentIsAdmin ? '撤销该用户的管理员权限？' : '授予该用户管理员权限？', {
    title: currentIsAdmin ? '撤销管理员' : '授予管理员',
    okText: '确认',
    type: currentIsAdmin ? 'danger' : 'default',
  })) return
  try { await api.adminToggleAdmin(userId); await loadAll(); success(currentIsAdmin ? '已撤销管理员权限' : '已授予管理员权限') }
  catch (e) { toastError(e?.response?.data?.detail || '操作失败') }
}

async function deleteUser(userId, username) {
  if (!await confirm(`确定删除用户 ${username}？此操作不可逆。`, { title: '删除用户', okText: '确认删除', type: 'danger' })) return
  try { await api.adminDeleteUser(userId); await loadAll(); success('用户已删除') }
  catch (e) { toastError(e?.response?.data?.detail || '操作失败') }
}

function openEditUser(u) {
  editUser.value = { id: u.id, username: u.username, display_name: u.display_name || '', password: '' }
}

async function saveEditUser() {
  if (!editUser.value) return
  editLoading.value = true
  try {
    const payload = {}
    if (editUser.value.username) payload.username = editUser.value.username
    if (editUser.value.display_name !== undefined) payload.display_name = editUser.value.display_name
    if (editUser.value.password) payload.password = editUser.value.password
    await api.adminUpdateUser(editUser.value.id, payload)
    await loadAll()
    success('用户信息已更新')
    editUser.value = null
  } catch (e) { toastError(e?.response?.data?.detail || '更新失败') }
  finally { editLoading.value = false }
}

async function deleteKey(keyId) {
  if (!await confirm('永久删除此 API Key？', { title: '删除 Key', okText: '确认删除', type: 'danger' })) return
  try { await api.adminDeleteKey(keyId); await loadAll(); success('Key 已删除') }
  catch (e) { toastError(e?.response?.data?.detail || '删除失败') }
}

async function setKeyScope(k, scope) {
  try {
    await api.adminSetKeyScope(k.id, scope)
    k.model_scope = scope
    success(scope === 'all' ? '已授权全部模型访问' : '已恢复默认权限')
  } catch (e) { toastError(e?.response?.data?.detail || '设置失败') }
}

async function deleteAccount(accountId, login) {
  if (!await confirm(`永久删除账号 ${login}？`, { title: '删除账号', okText: '确认删除', type: 'danger' })) return
  try { await api.adminDeleteAccount(accountId); await loadAll(); success('账号已删除') }
  catch (e) { toastError(e?.response?.data?.detail || '删除失败') }
}

async function disableAccount(accountId) {
  const idx = accounts.value.findIndex(x => x.account_id === accountId)
  const orig = accounts.value[idx]
  if (idx !== -1) accounts.value.splice(idx, 1, { ...orig, status: 'inactive', in_pool: false })
  try { await api.deleteGithubAccount(accountId); success('账号已停用') }
  catch (e) { if (idx !== -1) accounts.value.splice(idx, 1, orig); toastError(e?.response?.data?.detail || '操作失败') }
}

async function enableAccount(accountId) {
  const idx = accounts.value.findIndex(x => x.account_id === accountId)
  const orig = accounts.value[idx]
  if (idx !== -1) accounts.value.splice(idx, 1, { ...orig, status: 'active', in_pool: true })
  try { await api.enableGithubAccount(accountId); success('账号已启用') }
  catch (e) { if (idx !== -1) accounts.value.splice(idx, 1, orig); toastError(e?.response?.data?.detail || '操作失败') }
}

async function toggleAccount(accountId) {
  const a = accounts.value.find(x => x.account_id === accountId)
  if (!a) return
  if (a.status === 'inactive') await enableAccount(accountId)
  else await disableAccount(accountId)
}

function filteredUsers() {
  if (!search.value) return users.value
  const q = search.value.toLowerCase()
  return users.value.filter(u => u.username.toLowerCase().includes(q) || (u.display_name||'').toLowerCase().includes(q))
}
function filteredKeys() {
  if (!search.value) return keys.value
  const q = search.value.toLowerCase()
  return keys.value.filter(k => k.username?.toLowerCase().includes(q) || k.key_prefix?.toLowerCase().includes(q))
}
function filteredAccounts() {
  if (!search.value) return accounts.value
  const q = search.value.toLowerCase()
  return accounts.value.filter(a => a.github_login?.toLowerCase().includes(q) || a.owner_username?.toLowerCase().includes(q))
}

function fmtDate(ts) { return ts ? dayjs.unix(ts).format('MM-DD HH:mm') : '—' }
function fmtExp(ts)  { return ts ? dayjs.unix(ts).format('YYYY-MM-DD') : '永久' }

const tabs = [
  { id: 'users',     icon: Users,       label: '用户' },
  { id: 'keys',      icon: Key,         label: 'API Keys' },
  { id: 'accounts',  icon: Zap,         label: 'Copilot 账号' },
  { id: 'providers', icon: Globe,       label: '第三方接口' },
  { id: 'backup',    icon: Database,    label: '备份管理' },
  { id: 'settings',  icon: Settings,    label: '系统配置' },
  { id: 'logs',      icon: ScrollText,  label: '系统日志' },
]

function avatarHue(name) {
  let h = 0
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360
  return h
}

// ── 第三方接口（Provider）────────────────────────────────────────────────────
const providers = ref([])
const provLoading = ref(false)
const expandedProvider = ref(null)
const showAddProvider = ref(false)
const addProvForm = ref({ name: '', base_url: 'https://api.openai.com/v1', api_key: '', provider_type: 'openai_compat', quota_type: 'none', quota_config: '', notes: '', priority: 5 })
const addProvLoading = ref(false)
const fetchModelsResult = ref({}) // provider_id → { loading, models, error }
const showAddModelForm = ref({})  // provider_id → bool
const addModelForm = ref({})       // provider_id → { model_id, model_alias, is_public }
const modelTestResult = ref({})    // model_db_id → { loading, ok, msg }
const provTestResult = ref({})     // provider_id → { loading, ok, msg }
const editModelId = ref(null)       // model db id being caps-edited
const editModelForm = ref({})       // edit caps form state
const editProvId = ref(null)       // provider_id being edited
const editProvForm = ref({})       // edit form state
const editProvLoading = ref(false)

const quotaRefreshing = ref({})  // provider_id → bool
const quotaResult = ref({})       // provider_id → { ok, quota, error }

async function refreshProviderQuota(provId) {
  quotaRefreshing.value[provId] = true
  quotaResult.value[provId] = null
  try {
    const r = await fetch(`/api/admin/providers/${provId}/refresh-quota`, {
      method: 'POST', headers: { 'X-Session-Token': auth.sessionToken }
    })
    const data = await r.json()
    if (r.ok) {
      quotaResult.value[provId] = { ok: true, quota: data.quota }
      // Also update the provider in-list
      const idx = providers.value.findIndex(p => p.id === provId)
      if (idx !== -1) providers.value[idx] = { ...providers.value[idx], quota: data.quota }
    } else {
      quotaResult.value[provId] = { ok: false, error: data.detail || '刷新失败' }
    }
  } catch (e) {
    quotaResult.value[provId] = { ok: false, error: e.message }
  } finally {
    quotaRefreshing.value[provId] = false
  }
}

function startEditProvider(prov) {
  editProvId.value = prov.id
  editProvForm.value = {
    name: prov.name,
    base_url: prov.base_url,
    api_key: '',             // never pre-fill key for security
    provider_type: prov.provider_type,
    quota_type: prov.quota_type || 'none',
    quota_config: prov.quota_config || '',
    notes: prov.notes || '',
    priority: prov.priority ?? 5,
  }
}

async function saveEditProvider(provId) {
  editProvLoading.value = true
  try {
    const body = { ...editProvForm.value }
    if (!body.api_key) delete body.api_key          // don't send empty key
    if (!body.quota_config) delete body.quota_config
    const r = await fetch(`/api/admin/providers/${provId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
      body: JSON.stringify(body)
    })
    if (r.ok) {
      success('供应商已更新')
      editProvId.value = null
      await loadProviders()
    } else {
      const d = await r.json().catch(()=>({}))
      toastError(d.detail || '保存失败')
    }
  } finally { editProvLoading.value = false }
}

async function loadProviders() {
  provLoading.value = true
  try {
    const r = await fetch('/api/admin/providers', { headers: { 'X-Session-Token': auth.sessionToken } })
    if (r.ok) providers.value = await r.json()
  } catch(e) { toastError('加载第三方接口失败') }
  finally { provLoading.value = false }
}

async function createProvider() {
  if (!addProvForm.value.name || !addProvForm.value.base_url || !addProvForm.value.api_key) return
  addProvLoading.value = true
  try {
    const body = { ...addProvForm.value }
    if (!body.quota_config) delete body.quota_config
    const r = await fetch('/api/admin/providers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
      body: JSON.stringify(body)
    })
    if (r.ok) {
      success('供应商已添加')
      showAddProvider.value = false
      addProvForm.value = { name: '', base_url: 'https://api.openai.com/v1', api_key: '', provider_type: 'openai_compat', quota_type: 'none', quota_config: '', notes: '', priority: 5 }
      await loadProviders()
    } else {
      const d = await r.json().catch(()=>({}))
      toastError(d.detail || '添加失败')
    }
  } finally { addProvLoading.value = false }
}

async function deleteProvider(id, name) {
  if (!await confirm(`确定删除供应商「${name}」及其所有模型？`)) return
  const r = await fetch(`/api/admin/providers/${id}`, { method: 'DELETE', headers: { 'X-Session-Token': auth.sessionToken } })
  if (r.ok) { success('已删除'); await loadProviders() }
  else toastError('删除失败')
}

async function toggleProviderStatus(prov) {
  const newStatus = prov.status === 'active' ? 'inactive' : 'active'
  const r = await fetch(`/api/admin/providers/${prov.id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
    body: JSON.stringify({ status: newStatus })
  })
  if (r.ok) { await loadProviders() } else toastError('操作失败')
}

async function fetchModels(provId) {
  fetchModelsResult.value[provId] = { loading: true, models: [], error: null }
  try {
    const r = await fetch(`/api/admin/providers/${provId}/fetch-models`, {
      method: 'POST', headers: { 'X-Session-Token': auth.sessionToken }
    })
    const d = await r.json()
    if (r.ok) fetchModelsResult.value[provId] = { loading: false, models: d.models, error: null }
    else fetchModelsResult.value[provId] = { loading: false, models: [], error: d.detail || '获取失败' }
  } catch(e) {
    fetchModelsResult.value[provId] = { loading: false, models: [], error: String(e) }
  }
}

async function bulkImportModels(provId, models) {
  const payload = models.map(m => ({ model_id: m, model_alias: m, is_public: false }))
  const r = await fetch(`/api/admin/providers/${provId}/models/bulk-import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
    body: JSON.stringify({ models: payload })
  })
  const d = await r.json()
  if (r.ok) { success(`已导入 ${d.added} 个模型`); fetchModelsResult.value[provId] = null; await loadProviders() }
  else toastError(d.detail || '导入失败')
}

async function addModel(provId) {
  const f = addModelForm.value[provId]
  if (!f?.model_id) return
  const r = await fetch(`/api/admin/providers/${provId}/models`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
    body: JSON.stringify({ model_id: f.model_id, model_alias: f.model_alias || f.model_id, is_public: !!f.is_public })
  })
  if (r.ok) {
    success('已添加'); showAddModelForm.value[provId] = false; addModelForm.value[provId] = {}
    await loadProviders()
  } else {
    const d = await r.json().catch(()=>({})); toastError(d.detail || '添加失败')
  }
}

async function deleteModel(provId, modelDbId) {
  if (!await confirm('确定删除此模型？')) return
  const r = await fetch(`/api/admin/providers/${provId}/models/${modelDbId}`, {
    method: 'DELETE', headers: { 'X-Session-Token': auth.sessionToken }
  })
  if (r.ok) { success('已删除'); await loadProviders() } else toastError('删除失败')
}

async function toggleModel(provId, modelDbId, currentEnabled) {
  const r = await fetch(`/api/admin/providers/${provId}/models/${modelDbId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
    body: JSON.stringify({ enabled: !currentEnabled })
  })
  if (r.ok) { await loadProviders() } else { toastError('操作失败') }
}

async function toggleModelPublic(provId, modelDbId, currentPublic) {
  const r = await fetch(`/api/admin/providers/${provId}/models/${modelDbId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
    body: JSON.stringify({ is_public: !currentPublic })
  })
  if (r.ok) { await loadProviders() } else { toastError('操作失败') }
}

async function testModel(provId, modelDbId) {
  modelTestResult.value[modelDbId] = { loading: true }
  const r = await fetch(`/api/admin/providers/${provId}/models/${modelDbId}/test`, {
    method: 'POST', headers: { 'X-Session-Token': auth.sessionToken }
  })
  const d = await r.json().catch(()=>({}))
  modelTestResult.value[modelDbId] = { loading: false, ok: d.ok, msg: d.message || (r.ok ? 'OK' : '失败') }
}

async function testProvider(provId) {
  provTestResult.value[provId] = { loading: true }
  const r = await fetch(`/api/admin/providers/${provId}/test`, {
    method: 'POST', headers: { 'X-Session-Token': auth.sessionToken }
  })
  const d = await r.json().catch(()=>({}))
  provTestResult.value[provId] = { loading: false, ok: d.ok, msg: d.message || (r.ok ? 'OK' : '失败') }
}

function openModelCapsEdit(m) {
  if (editModelId.value === m.id) { editModelId.value = null; return }
  editModelId.value = m.id
  editModelForm.value = {
    model_name: m.model_name || '',
    context_length: m.context_length || '',
    max_output_tokens: m.max_output_tokens || '',
    max_prompt_tokens: m.max_prompt_tokens || '',
    supports_vision: !!m.supports_vision,
    supports_tools: m.supports_tools !== undefined ? !!m.supports_tools : true,
    supports_reasoning: !!m.supports_reasoning,
  }
}

async function saveModelCaps(provId, modelDbId) {
  const f = editModelForm.value
  const body = {
    model_name: f.model_name || null,
    context_length: f.context_length ? parseInt(f.context_length) : null,
    max_output_tokens: f.max_output_tokens ? parseInt(f.max_output_tokens) : null,
    max_prompt_tokens: f.max_prompt_tokens ? parseInt(f.max_prompt_tokens) : null,
    supports_vision: f.supports_vision,
    supports_tools: f.supports_tools,
    supports_reasoning: f.supports_reasoning,
  }
  const r = await fetch(`/api/admin/providers/${provId}/models/${modelDbId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
    body: JSON.stringify(body)
  })
  if (r.ok) { success('已保存'); editModelId.value = null; await loadProviders() }
  else toastError('保存失败')
}

// ── 系统配置 ──────────────────────────────────────────────────────────────────
const sysSettings = ref({ https_proxy: '', allow_registration: true })
const settingsLoading = ref(false)
const settingsSaving = ref(false)
const proxyTestResult = ref(null)
const proxyTesting = ref(false)
const proxyTestUrl = ref('https://www.google.com')
const restarting = ref(false)

// ── Create user ────────────────────────────────────────────────────────────────
const showCreateUser = ref(false)
const createUserForm = ref({ username: '', password: '', display_name: '', is_admin: false })
const createUserLoading = ref(false)

async function submitCreateUser() {
  if (!createUserForm.value.username.trim() || createUserForm.value.username.trim().length < 2) {
    toastError('用户名至少2位'); return
  }
  if (!createUserForm.value.password || createUserForm.value.password.length < 6) {
    toastError('密码至少6位'); return
  }
  createUserLoading.value = true
  try {
    await api.adminCreateUser({
      username: createUserForm.value.username.trim(),
      password: createUserForm.value.password,
      display_name: createUserForm.value.display_name.trim() || createUserForm.value.username.trim(),
      is_admin: createUserForm.value.is_admin,
    })
    success('用户已创建')
    showCreateUser.value = false
    createUserForm.value = { username: '', password: '', display_name: '', is_admin: false }
    await loadUsers()
  } catch (e) { toastError(e?.response?.data?.detail || '创建失败') }
  finally { createUserLoading.value = false }
}

async function loadSettings() {
  settingsLoading.value = true
  try {
    const r = await api.adminGetSettings()
    sysSettings.value = { ...r.data }
  } catch (e) { toastError('加载配置失败') }
  finally { settingsLoading.value = false }
}

async function saveSettings() {
  settingsSaving.value = true
  try {
    const r = await api.adminUpdateSettings(sysSettings.value)
    success(r.data?.message || '配置已保存，代理已立即生效')
  } catch (e) { toastError(e?.response?.data?.detail || '保存失败') }
  finally { settingsSaving.value = false }
}

async function testProxy() {
  proxyTesting.value = true
  proxyTestResult.value = null
  try {
    const r = await api.adminTestProxy(proxyTestUrl.value)
    proxyTestResult.value = r.data
  } catch (e) { toastError('测试请求失败') }
  finally { proxyTesting.value = false }
}

async function restartService() {
  restarting.value = true
  try {
    const r = await api.adminRestartService()
    if (r.data?.ok) {
      success('服务重启中，请稍候几秒后刷新页面…')
    } else {
      toastError(r.data?.message || '重启失败')
    }
  } catch (e) { toastError(e?.response?.data?.detail || '重启请求失败') }
  finally { setTimeout(() => { restarting.value = false }, 5000) }
}

const modelsRefreshing = ref(false)
async function refreshModelsList() {
  modelsRefreshing.value = true
  try {
    const res = await api.getAvailableModels()
    localStorage.setItem('hub_models_cache', JSON.stringify({ data: res.data, ts: Date.now() }))
    success('模型列表已刷新')
  } catch (e) { toastError('刷新失败: ' + (e?.response?.data?.detail || e.message)) }
  finally { modelsRefreshing.value = false }
}

// ── 系统日志（SSE 流式） ────────────────────────────────────────────────────
const logEntries = ref([])
const logsLoading = ref(false)   // true 只在历史加载阶段
const logsError = ref('')
const logLines = ref(200)
const logLevel = ref('')
const logSince = ref('1h')
const logAutoScroll = ref(true)
const logContainer = ref(null)
let _logEventSource = null       // 当前 EventSource 实例

const LOG_LEVEL_STYLE = {
  CRITICAL: { color: '#ff4060', bg: 'rgba(255,40,60,0.12)', label: 'CRIT' },
  ERROR:    { color: '#ff6060', bg: 'rgba(255,60,60,0.10)', label: 'ERR ' },
  WARNING:  { color: '#fbbf24', bg: 'rgba(251,191,36,0.08)', label: 'WARN' },
  INFO:     { color: '#00d4ff', bg: 'transparent',            label: 'INFO' },
  DEBUG:    { color: '#ffffff30', bg: 'transparent',           label: 'DBG ' },
}
function logStyle(level) { return LOG_LEVEL_STYLE[level] || LOG_LEVEL_STYLE.INFO }
function fmtLogTs(iso) { return iso ? dayjs(iso).format('MM-DD HH:mm:ss') : '—' }
function parseMsg(msg) {
  const m = msg.match(/"(GET|POST|PUT|DELETE|PATCH|HEAD)\s+(\S+)\s+HTTP\/\S+"\s+(\d+)/)
  if (m) return { type: 'http', method: m[1], path: m[2], status: parseInt(m[3]), raw: msg }
  return { type: 'text', raw: msg }
}
function statusColor(code) {
  if (code >= 500) return '#ff6060'
  if (code >= 400) return '#fbbf24'
  if (code >= 300) return '#a78bfa'
  if (code >= 200) return '#00e5a0'
  return '#ffffff60'
}

async function _scrollBottom() {
  await nextTick()
  if (logContainer.value) logContainer.value.scrollTop = logContainer.value.scrollHeight
}

function connectLogStream() {
  // 关闭旧连接
  if (_logEventSource) { _logEventSource.close(); _logEventSource = null }
  logEntries.value = []
  logsError.value = ''
  logsLoading.value = true   // 历史加载中

  const token = auth.sessionToken
  const params = new URLSearchParams({ token, since: logSince.value, level: logLevel.value, lines: logLines.value })
  const url = `/api/admin/logs/stream?${params}`

  const es = new EventSource(url)
  _logEventSource = es

  es.onmessage = async (e) => {
    try {
      const entry = JSON.parse(e.data)
      if (entry.type === 'history_end') {
        logsLoading.value = false  // 历史加载完毕，切换到实时模式
        if (logAutoScroll.value) await _scrollBottom()
        return
      }
      if (entry.error) { logsError.value = entry.error; return }
      logEntries.value.push(entry)
      // 限制最多 2000 条避免内存溢出
      if (logEntries.value.length > 2000) logEntries.value.shift()
      if (logAutoScroll.value) {
        const el = logContainer.value
        if (el) {
          const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 120
          if (nearBottom) await _scrollBottom()
        }
      }
    } catch {}
  }

  es.onerror = () => {
    logsLoading.value = false
    logsError.value = '连接已断开，点击刷新重连'
    es.close()
    _logEventSource = null
  }
}

function disconnectLogStream() {
  if (_logEventSource) { _logEventSource.close(); _logEventSource = null }
  logsLoading.value = false
}

// ── 账号连通测试 ───────────────────────────────────────────────────────────────
const accountTestResults = ref({})  // account_id → { ok, latency_ms, ... }
const accountTesting = ref({})      // account_id → bool

async function testAccount(accountId) {
  accountTesting.value = { ...accountTesting.value, [accountId]: true }
  try {
    const r = await api.adminTestAccount(accountId)
    accountTestResults.value = { ...accountTestResults.value, [accountId]: r.data }
  } catch (e) {
    accountTestResults.value = { ...accountTestResults.value, [accountId]: { ok: false, error: '请求失败' } }
  } finally {
    accountTesting.value = { ...accountTesting.value, [accountId]: false }
  }
}

onMounted(() => { loadAll(); loadSettings(); loadProviders() })
onUnmounted(() => { disconnectLogStream() })

// ── 备份管理 ─────────────────────────────────────────────────────────────────
const backups = ref([])
const backupConfig = ref({ enabled: true, interval_hours: 6, max_count: 10, backup_dir: '' })
const backupLoading = ref(false)
const backupConfigSaving = ref(false)
const backupCreating = ref(false)
const backupNote = ref('')
const restoring = ref(null)

async function loadBackups() {
  backupLoading.value = true
  try {
    const r = await fetch('/api/admin/backups', { headers: { 'X-Session-Token': auth.sessionToken } })
    if (r.ok) { const d = await r.json(); backups.value = d.backups }
    const rc = await fetch('/api/admin/backups/config', { headers: { 'X-Session-Token': auth.sessionToken } })
    if (rc.ok) backupConfig.value = await rc.json()
  } catch(e) { toastError('加载备份列表失败') }
  finally { backupLoading.value = false }
}

async function createBackup() {
  backupCreating.value = true
  try {
    const r = await fetch('/api/admin/backups', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
      body: JSON.stringify({ note: backupNote.value })
    })
    if (!r.ok) throw new Error(await r.text())
    const b = await r.json()
    success(`备份成功: ${b.filename}`)
    backupNote.value = ''
    await loadBackups()
  } catch(e) { toastError('备份失败: ' + e.message) }
  finally { backupCreating.value = false }
}

async function deleteBackup(id, filename) {
  if (!await confirm(`确认删除备份 ${filename}？`, { title: '删除备份', okText: '确认删除', type: 'danger' })) return
  const r = await fetch(`/api/admin/backups/${id}`, { method: 'DELETE', headers: { 'X-Session-Token': auth.sessionToken } })
  if (r.ok) { success('已删除'); await loadBackups() }
  else toastError('删除失败')
}

async function restoreBackup(id, filename) {
  if (!await confirm(`确认从 ${filename} 恢复数据库？\n\n恢复前会自动备份当前数据库。恢复后服务需要重启才能生效。`, { title: '恢复数据库', okText: '确认恢复', type: 'danger' })) return
  restoring.value = id
  try {
    const r = await fetch(`/api/admin/backups/${id}/restore`, { method: 'POST', headers: { 'X-Session-Token': auth.sessionToken } })
    if (!r.ok) throw new Error(await r.text())
    const d = await r.json()
    success(`已恢复: ${d.restored_from}。请重启服务使更改生效。`)
    await loadBackups()
  } catch(e) { toastError('恢复失败: ' + e.message) }
  finally { restoring.value = null }
}

async function saveBackupConfig() {
  backupConfigSaving.value = true
  try {
    const r = await fetch('/api/admin/backups/config', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'X-Session-Token': auth.sessionToken },
      body: JSON.stringify(backupConfig.value)
    })
    if (!r.ok) throw new Error(await r.text())
    success('备份配置已保存')
  } catch(e) { toastError('保存失败: ' + e.message) }
  finally { backupConfigSaving.value = false }
}

function downloadBackup(id) {
  window.open(`/api/admin/backups/${id}/download?token=${auth.sessionToken}`, '_blank')
}

function formatBytes(b) {
  if (b < 1024) return b + ' B'
  if (b < 1048576) return (b/1024).toFixed(1) + ' KB'
  return (b/1048576).toFixed(2) + ' MB'
}

function triggerLabel(t) {
  return { manual: '手动', schedule: '定时', startup: '启动', pre_restore: '恢复前' }[t] || t
}
function triggerColor(t) {
  return { manual: '#60a5fa', schedule: '#34d399', startup: '#a78bfa', pre_restore: '#fbbf24' }[t] || '#888'
}
</script>

<template>
  <div class="space-y-6 animate-fade-in">

    <!-- Header -->
    <div class="flex items-start justify-between">
      <div>
        <h1 class="text-2xl lg:text-3xl font-bold text-white tracking-tight">管理控制台</h1>
        <p class="text-white/30 text-sm mt-1">用户、API Keys 和 Copilot 账号管理</p>
      </div>
      <button @click="loadAll"
        class="flex items-center gap-2.5 px-5 py-2.5 rounded-xl text-sm font-medium transition-all"
        style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);"
        :class="{'opacity-40 pointer-events-none':loading}">
        <RefreshCw class="w-4 h-4" :class="{'animate-spin':loading}" />刷新
      </button>
    </div>

    <!-- Stat cards -->
    <div class="grid grid-cols-3 gap-2 sm:gap-5">
      <div v-for="({icon:Icon, label, value, accent}) in [
        {icon:Users, label:'用户数',     value:users.length,    accent:'#00d4ff'},
        {icon:Key,   label:'API Keys',   value:keys.length,     accent:'#8b5cf6'},
        {icon:Zap,   label:'Copilot 账号', value:accounts.length, accent:'#00e5a0'},
      ]" :key="label"
        class="rounded-xl sm:rounded-2xl p-3 sm:p-5 flex items-center gap-2 sm:gap-4 transition-all"
        style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);"
        @mouseover="$event.currentTarget.style.borderColor=accent+'30'"
        @mouseout="$event.currentTarget.style.borderColor='rgba(255,255,255,0.06)'">
        <div class="w-8 h-8 sm:w-11 sm:h-11 rounded-lg sm:rounded-xl flex items-center justify-center flex-shrink-0"
          :style="{background:`${accent}12`, border:`1px solid ${accent}22`}">
          <component :is="Icon" class="w-4 h-4 sm:w-5 sm:h-5" :style="{color:accent}" />
        </div>
        <div>
          <p class="text-xl sm:text-3xl font-bold text-white stat-number leading-none">{{ value }}</p>
          <p class="text-xs text-white/30 mt-1 sm:mt-1.5">{{ label }}</p>
        </div>
      </div>
    </div>

    <!-- Main table card -->
    <div class="rounded-2xl overflow-hidden"
      style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">

      <!-- Tab bar + search -->
      <div class="overflow-x-auto" style="border-bottom:1px solid rgba(255,255,255,0.05); scrollbar-width:none; -webkit-overflow-scrolling:touch;">
        <div class="flex items-center gap-0.5 sm:gap-1 px-2 sm:px-3 pt-2 pb-0 flex-nowrap">
          <button v-for="t in tabs" :key="t.id"
            @click="if(activeTab==='logs'&&t.id!=='logs') disconnectLogStream(); activeTab=t.id; search=''; if(t.id==='logs') connectLogStream(); if(t.id==='backup') loadBackups()"
            class="flex items-center gap-1.5 sm:gap-2 px-3 sm:px-5 py-3 sm:py-3.5 text-sm font-semibold rounded-t-xl transition-all border-b-2 relative whitespace-nowrap flex-shrink-0"
            :class="activeTab===t.id
              ? 'text-white border-[#00d4ff]'
              : 'text-white/30 border-transparent hover:text-white/60'">
            <component :is="t.icon" class="w-4 h-4 flex-shrink-0" />{{ t.label }}
          </button>

          <!-- Search: hidden on mobile, visible sm+ -->
          <div v-if="activeTab!=='settings' && activeTab!=='logs' && activeTab!=='backup'" class="hidden sm:flex ml-auto mr-2 mb-2 relative flex-shrink-0">
            <Search class="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-white/20 pointer-events-none" />
            <input v-model="search" type="text" placeholder="搜索…"
              class="input-dark pl-9 pr-4 py-2 rounded-xl text-sm w-36 focus:w-52 transition-all duration-200" />
          </div>
        </div>
      </div>
      <!-- Mobile search row -->
      <div v-if="activeTab!=='settings' && activeTab!=='logs' && activeTab!=='backup'" class="sm:hidden px-3 py-2" style="border-bottom:1px solid rgba(255,255,255,0.04);">
        <div class="relative">
          <Search class="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-white/20 pointer-events-none" />
          <input v-model="search" type="text" placeholder="搜索…"
            class="input-dark pl-9 pr-4 py-2 rounded-xl text-sm w-full" />
        </div>
      </div>

      <!-- Users table -->
      <div v-if="activeTab==='users'" class="overflow-x-auto">
        <!-- toolbar -->
        <div class="flex items-center justify-between px-4 py-2.5" style="border-bottom:1px solid rgba(255,255,255,0.04);">
          <span class="text-xs text-white/25">共 {{ filteredUsers().length }} 个用户</span>
          <button @click="showCreateUser = !showCreateUser"
            class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
            :style="showCreateUser
              ? 'background:rgba(0,212,255,0.12);color:#00d4ff;border:1px solid rgba(0,212,255,0.2);'
              : 'background:rgba(255,255,255,0.04);color:rgba(255,255,255,0.5);border:1px solid rgba(255,255,255,0.08);'">
            <span>{{ showCreateUser ? '✕ 取消' : '+ 新增用户' }}</span>
          </button>
        </div>

        <!-- create user form (inline collapsible) -->
        <div v-if="showCreateUser"
          class="mx-4 my-3 p-4 rounded-xl"
          style="background:rgba(0,212,255,0.04);border:1px solid rgba(0,212,255,0.12);">
          <p class="text-xs font-semibold mb-3" style="color:#00d4ff;">创建新用户</p>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="text-[10px] text-white/30 uppercase tracking-wider block mb-1">用户名 *</label>
              <input v-model="createUserForm.username" type="text" placeholder="username"
                class="w-full px-3 py-2 rounded-lg text-sm outline-none"
                style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);color:#fff;" />
            </div>
            <div>
              <label class="text-[10px] text-white/30 uppercase tracking-wider block mb-1">显示名称</label>
              <input v-model="createUserForm.display_name" type="text" placeholder="昵称（默认同用户名）"
                class="w-full px-3 py-2 rounded-lg text-sm outline-none"
                style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);color:#fff;" />
            </div>
            <div>
              <label class="text-[10px] text-white/30 uppercase tracking-wider block mb-1">密码 *（至少6位）</label>
              <input v-model="createUserForm.password" type="password" placeholder="••••••••"
                class="w-full px-3 py-2 rounded-lg text-sm outline-none"
                style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);color:#fff;" />
            </div>
            <div class="flex items-end gap-4">
              <label class="flex items-center gap-2 cursor-pointer pb-2">
                <input type="checkbox" v-model="createUserForm.is_admin" class="w-4 h-4 rounded accent-cyan-400" />
                <span class="text-sm text-white/50">设为管理员</span>
              </label>
              <button @click="submitCreateUser" :disabled="createUserLoading"
                class="ml-auto px-4 py-2 rounded-lg text-sm font-semibold transition-all disabled:opacity-40"
                style="background:rgba(0,212,255,0.15);color:#00d4ff;border:1px solid rgba(0,212,255,0.25);">
                {{ createUserLoading ? '创建中…' : '确认创建' }}
              </button>
            </div>
          </div>
        </div>
        <table class="w-full text-sm">
          <thead>
            <tr style="border-bottom:1px solid rgba(255,255,255,0.04);">
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">用户</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">角色</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">Keys</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">账号</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">注册时间</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-right text-xs text-white/25 font-medium uppercase tracking-widest">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="u in filteredUsers()" :key="u.id"
              class="transition-colors" style="border-bottom:1px solid rgba(255,255,255,0.03);"
              @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.02)'"
              @mouseout="$event.currentTarget.style.background=''">
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex items-center gap-3">
                  <div class="w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold flex-shrink-0 text-void"
                    :style="{background:`hsl(${avatarHue(u.username)},60%,60%)`}">
                    {{ u.username[0].toUpperCase() }}
                  </div>
                  <div>
                    <p class="font-medium text-white/80 leading-tight">{{ u.username }}</p>
                    <p v-if="u.display_name && u.display_name !== u.username" class="text-xs text-white/25 leading-tight mt-0.5">{{ u.display_name }}</p>
                  </div>
                </div>
              </td>
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <span :class="u.is_admin ? 'badge-active' : 'badge-inactive'"
                  class="text-xs px-2.5 py-1 rounded-full font-semibold">
                  {{ u.is_admin ? '⚡ 管理员' : '用户' }}
                </span>
              </td>
              <td class="hidden sm:table-cell px-6 py-4 text-white/40 stat-number">{{ u.key_count ?? 0 }}</td>
              <td class="hidden sm:table-cell px-6 py-4 text-white/40 stat-number">{{ u.account_count ?? 0 }}</td>
              <td class="hidden sm:table-cell px-6 py-4 text-xs text-white/25 font-mono">{{ fmtDate(u.created_at) }}</td>
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex items-center justify-end gap-1.5" v-if="u.id !== auth.userId">
                  <button @click="openEditUser(u)"
                    class="p-2 rounded-lg transition-all text-white/20"
                    title="编辑用户"
                    @mouseover="$event.currentTarget.style.color='#00d4ff'; $event.currentTarget.style.background='rgba(0,212,255,0.08)'"
                    @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'; $event.currentTarget.style.background=''">
                    <Pencil class="w-4 h-4" />
                  </button>
                  <button @click="toggleAdmin(u.id, u.is_admin)"
                    class="p-2 rounded-lg transition-all text-white/20"
                    :title="u.is_admin ? '撤销管理员' : '设为管理员'"
                    @mouseover="$event.currentTarget.style.color='#fbbf24'; $event.currentTarget.style.background='rgba(251,191,36,0.08)'"
                    @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'; $event.currentTarget.style.background=''">
                    <ShieldOff v-if="u.is_admin" class="w-4 h-4" />
                    <Shield v-else class="w-4 h-4" />
                  </button>
                  <button @click="deleteUser(u.id, u.username)"
                    class="p-2 rounded-lg transition-all text-white/20"
                    title="删除用户"
                    @mouseover="$event.currentTarget.style.color='#fb7185'; $event.currentTarget.style.background='rgba(251,113,133,0.08)'"
                    @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'; $event.currentTarget.style.background=''">
                    <Trash2 class="w-4 h-4" />
                  </button>
                </div>
                <span v-else class="text-xs text-white/15 px-2">当前用户</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Keys table -->
      <div v-else-if="activeTab==='keys'" class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr style="border-bottom:1px solid rgba(255,255,255,0.04);">
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">Key</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">所属用户</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">状态</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">权限范围</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">到期</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">最后使用</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-right text-xs text-white/25 font-medium uppercase tracking-widest">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="k in filteredKeys()" :key="k.id"
              class="transition-colors" style="border-bottom:1px solid rgba(255,255,255,0.03);"
              @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.02)'"
              @mouseout="$event.currentTarget.style.background=''">
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex items-center gap-2.5">
                  <code class="text-xs font-mono px-2.5 py-1.5 rounded-lg" style="background:rgba(0,212,255,0.08); color:#00d4ff; border:1px solid rgba(0,212,255,0.15);">{{ k.key_prefix }}…</code>
                  <span v-if="k.name" class="text-xs text-white/25 hidden sm:inline">{{ k.name }}</span>
                </div>
              </td>
              <td class="px-3 sm:px-6 py-3 sm:py-4 text-sm text-white/50 font-medium">{{ k.username || '—' }}</td>
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <span :class="k.is_active ? 'badge-active' : 'badge-disabled'"
                  class="text-xs px-2.5 py-1 rounded-full font-semibold">
                  {{ k.is_active ? '有效' : '已禁用' }}
                </span>
              </td>
              <!-- 权限范围 -->
              <td class="hidden sm:table-cell px-6 py-4">
                <div class="flex items-center gap-2">
                  <span class="text-xs px-2.5 py-1 rounded-full font-semibold"
                    :style="k.model_scope === 'all'
                      ? 'background:rgba(168,85,247,0.15);color:#c084fc;border:1px solid rgba(168,85,247,0.3)'
                      : 'background:rgba(255,255,255,0.05);color:rgba(255,255,255,0.3);border:1px solid rgba(255,255,255,0.08)'">
                    {{ k.model_scope === 'all' ? '全部模型' : '默认' }}
                  </span>
                  <button v-if="k.model_scope !== 'all'"
                    @click="setKeyScope(k, 'all')"
                    class="text-xs px-2 py-0.5 rounded transition-all"
                    title="授权访问全部模型"
                    style="color:rgba(168,85,247,0.7);border:1px solid rgba(168,85,247,0.3)"
                    @mouseover="$event.currentTarget.style.borderColor='rgba(168,85,247,0.7)';$event.currentTarget.style.color='#c084fc';$event.currentTarget.style.background='rgba(168,85,247,0.1)'"
                    @mouseout="$event.currentTarget.style.borderColor='rgba(168,85,247,0.3)';$event.currentTarget.style.color='rgba(168,85,247,0.7)';$event.currentTarget.style.background=''">
                    授权
                  </button>
                  <button v-else
                    @click="setKeyScope(k, 'default')"
                    class="text-xs px-2 py-0.5 rounded transition-all"
                    title="撤销全部模型权限，恢复默认"
                    style="color:rgba(239,68,68,0.7);border:1px solid rgba(239,68,68,0.3)"
                    @mouseover="$event.currentTarget.style.borderColor='rgba(239,68,68,0.7)';$event.currentTarget.style.color='#f87171';$event.currentTarget.style.background='rgba(239,68,68,0.1)'"
                    @mouseout="$event.currentTarget.style.borderColor='rgba(239,68,68,0.3)';$event.currentTarget.style.color='rgba(239,68,68,0.7)';$event.currentTarget.style.background=''">
                    撤销
                  </button>
                </div>
              </td>
              <td class="hidden sm:table-cell px-6 py-4 text-xs text-white/25 font-mono">{{ fmtExp(k.expires_at) }}</td>
              <td class="hidden sm:table-cell px-6 py-4 text-xs text-white/25 font-mono">{{ fmtDate(k.last_used_at) }}</td>
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex justify-end">
                  <button @click="deleteKey(k.id)"
                    class="p-2 rounded-lg transition-all text-white/20"
                    title="删除 Key"
                    @mouseover="$event.currentTarget.style.color='#fb7185'; $event.currentTarget.style.background='rgba(251,113,133,0.08)'"
                    @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'; $event.currentTarget.style.background=''">
                    <Trash2 class="w-4 h-4" />
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Accounts table -->
      <div v-else-if="activeTab==='accounts'" class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr style="border-bottom:1px solid rgba(255,255,255,0.04);">
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">GitHub 账号</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">添加者</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">状态</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">计划</th>
              <th class="hidden sm:table-cell px-6 py-4 text-left text-xs text-white/25 font-medium uppercase tracking-widest">连通测试</th>
              <th class="px-3 sm:px-6 py-3 sm:py-4 text-right text-xs text-white/25 font-medium uppercase tracking-widest">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in filteredAccounts()" :key="a.account_id"
              class="transition-colors" style="border-bottom:1px solid rgba(255,255,255,0.03);"
              @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.02)'"
              @mouseout="$event.currentTarget.style.background=''">
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex items-center gap-3">
                  <img :src="`/avatar/${a.github_login}`"
                    class="w-8 h-8 rounded-lg object-cover" style="background:rgba(255,255,255,0.06);" />
                  <span class="font-medium text-white/70">{{ a.github_login }}</span>
                </div>
              </td>
              <td class="hidden sm:table-cell px-6 py-4 text-sm text-white/35">{{ a.owner_display_name || a.owner_username || '—' }}</td>
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex items-center gap-2">
                  <span class="w-2 h-2 rounded-full flex-shrink-0"
                    :class="a.status==='active' ? 'dot-pulse' : ''"
                    :style="{background: a.status==='active' ? '#00e5a0' : a.status==='error' ? '#fb7185' : '#fbbf24'}" />
                  <span :class="a.status==='active' ? 'badge-active' : a.status==='error' ? 'badge-error' : 'badge-limited'"
                    class="text-xs px-2.5 py-1 rounded-full font-semibold">
                    {{ a.status }}
                  </span>
                </div>
              </td>
              <td class="hidden sm:table-cell px-6 py-4 text-xs text-white/25">{{ a.copilot_plan || a.account_type || '—' }}</td>
              <!-- Connectivity test cell -->
              <td class="hidden sm:table-cell px-6 py-4">
                <div class="flex items-center gap-2">
                  <button @click="testAccount(a.account_id)" :disabled="accountTesting[a.account_id]"
                    class="px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                    style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);"
                    :class="{'opacity-40 pointer-events-none': accountTesting[a.account_id]}">
                    {{ accountTesting[a.account_id] ? '…' : '测试' }}
                  </button>
                  <span v-if="accountTestResults[a.account_id]" class="text-xs font-semibold"
                    :style="accountTestResults[a.account_id].ok ? 'color:#00e5a0' : 'color:#fb7185'"
                    :title="accountTestResults[a.account_id].error || `${accountTestResults[a.account_id].model_count} 个模型`">
                    {{ accountTestResults[a.account_id].ok
                      ? `✓ ${accountTestResults[a.account_id].latency_ms}ms`
                      : `✗ ${accountTestResults[a.account_id].error || '失败'}` }}
                  </span>
                </div>
              </td>
              <td class="px-3 sm:px-6 py-3 sm:py-4">
                <div class="flex justify-end gap-1">
                  <!-- Toggle enable/disable (single button, same position) -->
                  <button @click="toggleAccount(a.account_id)"
                    class="p-2 rounded-lg transition-all text-white/20"
                    :title="a.status === 'inactive' ? '重新启用' : '停用账号'"
                    @mouseover="$event.currentTarget.style.color = a.status === 'inactive' ? '#00e5a0' : '#fbbf24'; $event.currentTarget.style.background = a.status === 'inactive' ? 'rgba(0,229,160,0.08)' : 'rgba(251,191,36,0.08)'"
                    @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'; $event.currentTarget.style.background=''">
                    <RotateCcw v-if="a.status === 'inactive'" class="w-4 h-4" />
                    <PowerOff v-else class="w-4 h-4" />
                  </button>
                  <button @click="deleteAccount(a.account_id, a.github_login)"
                    class="p-2 rounded-lg transition-all text-white/20"
                    title="删除账号"
                    @mouseover="$event.currentTarget.style.color='#fb7185'; $event.currentTarget.style.background='rgba(251,113,133,0.08)'"
                    @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'; $event.currentTarget.style.background=''">
                    <Trash2 class="w-4 h-4" />
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Empty -->
      <div v-if="!loading && (
        (activeTab==='users' && !filteredUsers().length) ||
        (activeTab==='keys' && !filteredKeys().length) ||
        (activeTab==='accounts' && !filteredAccounts().length)
      )" class="py-16 text-center text-white/20 text-sm">
        {{ search ? `没有匹配 "${search}" 的结果` : '暂无数据' }}
      </div>

      <!-- Empty -->
      <div v-if="!loading && (
        (activeTab==='users' && !filteredUsers().length) ||
        (activeTab==='keys' && !filteredKeys().length) ||
        (activeTab==='accounts' && !filteredAccounts().length)
      )" class="py-16 text-center text-white/20 text-sm">
        {{ search ? `没有匹配 "${search}" 的结果` : '暂无数据' }}
      </div>

      <!-- Providers tab -->
      <div v-if="activeTab==='providers'" class="p-4 sm:p-6 space-y-4">

        <!-- Toolbar -->
        <div class="flex items-center justify-between gap-3">
          <div>
            <p class="text-sm text-white/50">管理第三方 API 供应商，支持任意 OpenAI 兼容接口</p>
          </div>
          <button @click="showAddProvider=!showAddProvider"
            class="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold transition-all flex-shrink-0"
            style="background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.25); color:#00d4ff;">
            <Plus class="w-4 h-4" />添加供应商
          </button>
        </div>

        <!-- Add provider form -->
        <div v-if="showAddProvider" class="rounded-2xl p-4 sm:p-5 space-y-4"
          style="background:rgba(0,212,255,0.03); border:1px solid rgba(0,212,255,0.15);">
          <h4 class="text-sm font-semibold text-white/80">添加供应商</h4>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-xs text-white/40 mb-1">名称</label>
              <input v-model="addProvForm.name" placeholder="如：阿里云 DashScope" class="input-dark w-full px-3 py-2 rounded-xl text-sm" />
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1">Base URL</label>
              <input v-model="addProvForm.base_url" placeholder="https://dashscope.aliyuncs.com/compatible-mode/v1" class="input-dark w-full px-3 py-2 rounded-xl text-sm font-mono" />
              <p class="text-xs mt-1 font-mono"
                style="color:rgba(255,255,255,0.2);">
                → {{ addProvForm.base_url || '…' }}/{{ addProvForm.provider_type==='anthropic' ? 'messages' : 'chat/completions' }}
              </p>
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1">API Key</label>
              <input v-model="addProvForm.api_key" type="password" placeholder="sk-..." class="input-dark w-full px-3 py-2 rounded-xl text-sm font-mono" />
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1">接口类型</label>
              <select v-model="addProvForm.provider_type" class="input-dark w-full px-3 py-2 rounded-xl text-sm">
                <option value="openai_compat">OpenAI Compatible</option>
                <option value="anthropic">Anthropic</option>
              </select>
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1">配额查询</label>
              <select v-model="addProvForm.quota_type" class="input-dark w-full px-3 py-2 rounded-xl text-sm">
                <option value="none">不查询（按请求量负载）</option>
                <option value="openai_usage">OpenAI Usage API</option>
                <option value="minimax_coding_plan">MiniMax Coding Plan</option>
                <option value="custom">自定义 HTTP 查询</option>
              </select>
            </div>
            <div v-if="addProvForm.quota_type==='custom'">
              <label class="block text-xs text-white/40 mb-1">配额 JSON 配置</label>
              <textarea v-model="addProvForm.quota_config" rows="3" placeholder='{"url":"...","remaining_path":"data.remaining"}'
                class="input-dark w-full px-3 py-2 rounded-xl text-xs font-mono" />
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1">优先级 <span class="text-white/20">（1–10，越高越优先）</span></label>
              <div class="flex items-center gap-3">
                <input type="range" v-model.number="addProvForm.priority" min="1" max="10" step="1"
                  class="flex-1 accent-emerald-400" />
                <span class="w-6 text-center text-sm font-bold tabular-nums"
                  :style="{color: addProvForm.priority>=8?'#00e5a0':addProvForm.priority>=5?'#fbbf24':'#fb7185'}">
                  {{ addProvForm.priority }}
                </span>
              </div>
            </div>
          </div>
          <div class="flex gap-2">
            <button @click="createProvider" :disabled="addProvLoading"
              class="px-4 py-2 rounded-xl text-sm font-semibold transition-all"
              style="background:rgba(0,229,160,0.12); border:1px solid rgba(0,229,160,0.25); color:#00e5a0;"
              :class="{'opacity-40 pointer-events-none':addProvLoading}">
              {{ addProvLoading ? '添加中…' : '确认添加' }}
            </button>
            <button @click="showAddProvider=false" class="px-4 py-2 rounded-xl text-sm text-white/30 hover:text-white/60 transition-colors"
              style="border:1px solid rgba(255,255,255,0.06);">取消</button>
          </div>
        </div>

        <!-- Loading -->
        <div v-if="provLoading" class="py-12 flex items-center justify-center gap-3 text-white/30">
          <Loader2 class="w-5 h-5 animate-spin" /><span class="text-sm">加载中…</span>
        </div>

        <!-- Empty -->
        <div v-else-if="!providers.length" class="py-12 text-center text-white/20 text-sm">
          <Globe class="w-10 h-10 mx-auto mb-3 opacity-20" />
          <p>暂无第三方接口，点击「添加供应商」开始</p>
        </div>

        <!-- Provider cards -->
        <div v-else class="space-y-3">
          <div v-for="prov in providers" :key="prov.id"
            class="rounded-2xl overflow-hidden"
            style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.07);">

            <!-- Provider header -->
            <div class="flex items-center gap-3 px-4 py-3 cursor-pointer select-none"
              @click="expandedProvider = expandedProvider===prov.id ? null : prov.id"
              style="border-bottom:1px solid rgba(255,255,255,0.05);">
              <div class="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
                :style="prov.status==='active' ? 'background:rgba(0,229,160,0.1);' : 'background:rgba(255,255,255,0.05);'">
                <Globe class="w-4 h-4" :style="prov.status==='active' ? 'color:#00e5a0;' : 'color:rgba(255,255,255,0.3);'" />
              </div>
              <div class="flex-1 min-w-0">
                <div class="flex items-center gap-2 flex-wrap">
                  <span class="text-sm font-semibold text-white/80">{{ prov.name }}</span>
                  <span class="text-xs px-2 py-0.5 rounded-full font-medium"
                    :style="prov.provider_type==='anthropic'
                      ? 'background:rgba(251,146,60,0.1); color:#fb923c; border:1px solid rgba(251,146,60,0.2);'
                      : 'background:rgba(0,212,255,0.08); color:#00d4ff; border:1px solid rgba(0,212,255,0.15);'">
                    {{ prov.provider_type === 'anthropic' ? 'Anthropic' : 'OpenAI Compat' }}
                  </span>
                  <span class="text-xs px-2 py-0.5 rounded-full"
                    :style="prov.status==='active'
                      ? 'background:rgba(0,229,160,0.08); color:#00e5a0; border:1px solid rgba(0,229,160,0.15);'
                      : 'background:rgba(255,255,255,0.04); color:rgba(255,255,255,0.3); border:1px solid rgba(255,255,255,0.07);'">
                    {{ prov.status === 'active' ? '运行中' : '已停用' }}
                  </span>
                  <span class="text-xs text-white/25">{{ prov.models?.length || 0 }} 个模型</span>
                  <!-- Priority badge -->
                  <span class="text-xs px-1.5 py-0.5 rounded-full font-mono font-bold"
                    :style="(prov.priority||5)>=8
                      ? 'background:rgba(0,229,160,0.08); color:#00e5a0; border:1px solid rgba(0,229,160,0.15);'
                      : (prov.priority||5)>=5
                        ? 'background:rgba(251,191,36,0.08); color:#fbbf24; border:1px solid rgba(251,191,36,0.15);'
                        : 'background:rgba(251,113,133,0.08); color:#fb7185; border:1px solid rgba(251,113,133,0.15);'">
                    P{{ prov.priority || 5 }}
                  </span>
                </div>
                <p class="text-xs text-white/25 font-mono mt-0.5 truncate">{{ prov.base_url }}</p>
              </div>
              <!-- Actions -->
              <div class="flex items-center gap-1 flex-shrink-0" @click.stop>
                <button @click="testProvider(prov.id)"
                  class="px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                  style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.4);">
                  <span v-if="provTestResult[prov.id]?.loading">…</span>
                  <span v-else>测试</span>
                </button>
                <span v-if="provTestResult[prov.id] && !provTestResult[prov.id].loading"
                  class="text-xs font-semibold"
                  :style="provTestResult[prov.id].ok ? 'color:#00e5a0' : 'color:#fb7185'">
                  {{ provTestResult[prov.id].ok ? `✓ ${provTestResult[prov.id].msg}` : `✗` }}
                </span>
                <button @click="editProvId===prov.id ? editProvId=null : startEditProvider(prov)"
                  class="p-1.5 rounded-lg transition-all"
                  :style="editProvId===prov.id ? 'color:#00d4ff; background:rgba(0,212,255,0.1);' : 'color:rgba(255,255,255,0.2);'"
                  title="编辑配置">
                  <Pencil class="w-4 h-4" />
                </button>
                <button @click="toggleProviderStatus(prov)"
                  class="p-1.5 rounded-lg transition-all text-white/20 hover:text-white/60"
                  :title="prov.status==='active' ? '停用' : '启用'">
                  <PowerOff class="w-4 h-4" />
                </button>
                <button @click="deleteProvider(prov.id, prov.name)"
                  class="p-1.5 rounded-lg transition-all text-white/20 hover:text-red-400">
                  <Trash2 class="w-4 h-4" />
                </button>
                <ChevronRight class="w-4 h-4 text-white/20 transition-transform"
                  :class="expandedProvider===prov.id ? 'rotate-90' : ''" />
              </div>
            </div>

            <!-- Edit form (shown below header when editing) -->
            <div v-if="editProvId===prov.id" class="px-4 pb-4 pt-1 space-y-3"
              style="border-bottom:1px solid rgba(255,255,255,0.05);">
              <p class="text-xs text-white/40 pt-2 font-medium">编辑供应商配置</p>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label class="block text-xs text-white/30 mb-1">名称</label>
                  <input v-model="editProvForm.name" class="input-dark w-full px-3 py-2 rounded-xl text-sm" />
                </div>
                <div>
                  <label class="block text-xs text-white/30 mb-1">Base URL</label>
                  <input v-model="editProvForm.base_url" class="input-dark w-full px-3 py-2 rounded-xl text-sm font-mono" />
                  <p class="text-xs mt-1 font-mono" style="color:rgba(255,255,255,0.2);">
                    → {{ editProvForm.base_url || '…' }}/{{ editProvForm.provider_type==='anthropic' ? 'messages' : 'chat/completions' }}
                  </p>
                </div>
                <div>
                  <label class="block text-xs text-white/30 mb-1">API Key <span class="text-white/20">（留空不修改）</span></label>
                  <input v-model="editProvForm.api_key" type="password" placeholder="输入新 Key 以替换" class="input-dark w-full px-3 py-2 rounded-xl text-sm font-mono" />
                </div>
                <div>
                  <label class="block text-xs text-white/30 mb-1">接口类型</label>
                  <select v-model="editProvForm.provider_type" class="input-dark w-full px-3 py-2 rounded-xl text-sm">
                    <option value="openai_compat">OpenAI Compatible</option>
                    <option value="anthropic">Anthropic</option>
                  </select>
                </div>
                <div>
                  <label class="block text-xs text-white/30 mb-1">配额查询</label>
                  <select v-model="editProvForm.quota_type" class="input-dark w-full px-3 py-2 rounded-xl text-sm">
                    <option value="none">不查询（按请求量负载）</option>
                    <option value="openai_usage">OpenAI Usage API</option>
                    <option value="minimax_coding_plan">MiniMax Coding Plan</option>
                    <option value="custom">自定义 HTTP 查询</option>
                  </select>
                </div>
                <div v-if="editProvForm.quota_type==='custom'">
                  <label class="block text-xs text-white/30 mb-1">配额 JSON 配置</label>
                  <textarea v-model="editProvForm.quota_config" rows="3"
                    class="input-dark w-full px-3 py-2 rounded-xl text-xs font-mono" />
                </div>
                <div class="sm:col-span-2">
                  <label class="block text-xs text-white/30 mb-1">优先级 <span class="text-white/20">（1–10，越高越优先）</span></label>
                  <div class="flex items-center gap-3">
                    <input type="range" v-model.number="editProvForm.priority" min="1" max="10" step="1"
                      class="flex-1 accent-emerald-400" />
                    <span class="w-6 text-center text-sm font-bold tabular-nums"
                      :style="{color: editProvForm.priority>=8?'#00e5a0':editProvForm.priority>=5?'#fbbf24':'#fb7185'}">
                      {{ editProvForm.priority }}
                    </span>
                  </div>
                </div>
                <div class="sm:col-span-2">
                  <label class="block text-xs text-white/30 mb-1">备注</label>
                  <input v-model="editProvForm.notes" placeholder="可选" class="input-dark w-full px-3 py-2 rounded-xl text-sm" />
                </div>
              </div>
              <div class="flex gap-2 pt-1">
                <button @click="saveEditProvider(prov.id)" :disabled="editProvLoading"
                  class="px-4 py-2 rounded-xl text-sm font-semibold transition-all"
                  style="background:rgba(0,229,160,0.12); border:1px solid rgba(0,229,160,0.25); color:#00e5a0;"
                  :class="{'opacity-40 pointer-events-none':editProvLoading}">
                  {{ editProvLoading ? '保存中…' : '保存修改' }}
                </button>
                <button @click="editProvId=null" class="px-4 py-2 rounded-xl text-sm text-white/30 hover:text-white/60 transition-colors"
                  style="border:1px solid rgba(255,255,255,0.06);">取消</button>
              </div>
            </div>

            <!-- Expanded: models -->
            <div v-if="expandedProvider===prov.id" class="p-4 space-y-4">

              <!-- Fetch models bar -->
              <div class="flex flex-wrap items-center gap-2">
                <button @click="fetchModels(prov.id)"
                  :disabled="fetchModelsResult[prov.id]?.loading"
                  class="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                  style="background:rgba(139,92,246,0.1); border:1px solid rgba(139,92,246,0.2); color:#a78bfa;">
                  <RefreshCw class="w-3.5 h-3.5" :class="fetchModelsResult[prov.id]?.loading ? 'animate-spin':''"/>
                  {{ fetchModelsResult[prov.id]?.loading ? '获取中…' : '自动获取模型列表' }}
                </button>
                <button @click="showAddModelForm[prov.id]=!showAddModelForm[prov.id]"
                  class="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                  style="background:rgba(0,212,255,0.08); border:1px solid rgba(0,212,255,0.15); color:#00d4ff;">
                  <Plus class="w-3.5 h-3.5" />手动添加模型
                </button>
                <button v-if="prov.quota_type && prov.quota_type!=='none'"
                  @click="refreshProviderQuota(prov.id)"
                  :disabled="quotaRefreshing[prov.id]"
                  class="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                  style="background:rgba(251,191,36,0.08); border:1px solid rgba(251,191,36,0.15); color:#fbbf24;">
                  <RefreshCw class="w-3.5 h-3.5" :class="quotaRefreshing[prov.id] ? 'animate-spin':''"/>
                  {{ quotaRefreshing[prov.id] ? '查询中…' : '刷新配额' }}
                </button>
              </div>

              <!-- Quota display -->
              <div v-if="prov.quota && Object.keys(prov.quota).length" class="rounded-xl p-3 space-y-2"
                style="background:rgba(251,191,36,0.04); border:1px solid rgba(251,191,36,0.1);">
                <p class="text-xs font-medium" style="color:rgba(251,191,36,0.7);">配额状态</p>
                <div class="space-y-1.5">
                  <div v-for="(q, modelId) in prov.quota" :key="modelId" class="flex items-center gap-3">
                    <span class="text-xs font-mono text-white/50 flex-shrink-0 w-32 truncate" :title="modelId">
                      {{ modelId || '全局' }}
                    </span>
                    <div class="flex-1 h-1.5 rounded-full overflow-hidden" style="background:rgba(255,255,255,0.06);">
                      <div class="h-full rounded-full transition-all"
                        :style="{
                          width: q.quota_limit || q.limit ? `${Math.min(100, ((q.quota_remaining ?? q.remaining ?? 0) / (q.quota_limit ?? q.limit)) * 100)}%` : '0%',
                          background: (() => { const pct = q.quota_limit||q.limit ? ((q.quota_remaining??q.remaining??0)/(q.quota_limit??q.limit))*100 : 0; return pct > 50 ? '#00e5a0' : pct > 20 ? '#fbbf24' : '#fb7185' })()
                        }" />
                    </div>
                    <span class="text-xs font-mono flex-shrink-0" style="color:rgba(255,255,255,0.5);">
                      {{ q.quota_remaining ?? q.remaining ?? '?' }} / {{ q.quota_limit ?? q.limit ?? '?' }}
                    </span>
                    <span v-if="q.quota_reset_at || q.reset_at" class="text-xs flex-shrink-0" style="color:rgba(255,255,255,0.2);">
                      ↻ {{ (() => { const v = q.quota_reset_at || q.reset_at; if (!v) return ''; if (typeof v === 'number') { const d = new Date(v * 1000); return d.toISOString().replace('T',' ').replace('Z','').slice(0,19); } return String(v).replace('T',' ').replace('Z',''); })() }}
                    </span>
                  </div>
                </div>
              </div>

              <!-- Fetch models result -->
              <div v-if="fetchModelsResult[prov.id] && !fetchModelsResult[prov.id].loading && fetchModelsResult[prov.id].models?.length"
                class="rounded-xl p-3 space-y-2" style="background:rgba(139,92,246,0.05); border:1px solid rgba(139,92,246,0.1);">
                <p class="text-xs text-white/50">获取到 {{ fetchModelsResult[prov.id].models.length }} 个模型，确认导入：</p>
                <div class="flex flex-wrap gap-1.5">
                  <span v-for="m in fetchModelsResult[prov.id].models.slice(0,20)" :key="m"
                    class="text-xs px-2 py-0.5 rounded-full font-mono"
                    style="background:rgba(139,92,246,0.1); color:#a78bfa;">{{ m }}</span>
                  <span v-if="fetchModelsResult[prov.id].models.length>20" class="text-xs text-white/30 px-2 py-0.5">
                    +{{ fetchModelsResult[prov.id].models.length - 20 }} 个
                  </span>
                </div>
                <button @click="bulkImportModels(prov.id, fetchModelsResult[prov.id].models)"
                  class="px-3 py-1.5 rounded-lg text-xs font-semibold transition-all mt-1"
                  style="background:rgba(0,229,160,0.12); border:1px solid rgba(0,229,160,0.2); color:#00e5a0;">
                  全部导入（{{ fetchModelsResult[prov.id].models.length }} 个）
                </button>
              </div>
              <div v-if="fetchModelsResult[prov.id]?.error" class="text-xs text-red-400 px-2">
                {{ fetchModelsResult[prov.id].error }}
              </div>

              <!-- Manual add model form -->
              <div v-if="showAddModelForm[prov.id]" class="rounded-xl p-3 space-y-3"
                style="background:rgba(0,212,255,0.03); border:1px solid rgba(0,212,255,0.1);">
                <div class="grid grid-cols-2 gap-2">
                  <div>
                    <label class="text-xs text-white/30 block mb-1">Model ID（供应商侧）</label>
                    <input :value="addModelForm[prov.id]?.model_id||''"
                      @input="addModelForm[prov.id]={...addModelForm[prov.id]||{}, model_id:$event.target.value}"
                      placeholder="qwen-coder-plus-latest" class="input-dark w-full px-3 py-1.5 rounded-lg text-xs font-mono" />
                  </div>
                  <div>
                    <label class="text-xs text-white/30 block mb-1">Model Alias（对外名称）</label>
                    <input :value="addModelForm[prov.id]?.model_alias||addModelForm[prov.id]?.model_id||''"
                      @input="addModelForm[prov.id]={...addModelForm[prov.id]||{}, model_alias:$event.target.value}"
                      placeholder="qwen-coder-plus" class="input-dark w-full px-3 py-1.5 rounded-lg text-xs font-mono" />
                  </div>
                </div>
                <label class="flex items-center gap-2 text-xs text-white/50 cursor-pointer">
                  <input type="checkbox" :checked="addModelForm[prov.id]?.is_public"
                    @change="addModelForm[prov.id]={...addModelForm[prov.id]||{}, is_public:$event.target.checked}"
                    class="rounded" />
                  公共模型（无需 Copilot 账号即可使用）
                </label>
                <div class="flex gap-2">
                  <button @click="addModel(prov.id)"
                    class="px-3 py-1.5 rounded-lg text-xs font-semibold"
                    style="background:rgba(0,229,160,0.12); border:1px solid rgba(0,229,160,0.2); color:#00e5a0;">
                    添加
                  </button>
                  <button @click="showAddModelForm[prov.id]=false"
                    class="px-3 py-1.5 rounded-lg text-xs text-white/30 hover:text-white/60"
                    style="border:1px solid rgba(255,255,255,0.07);">取消</button>
                </div>
              </div>

              <!-- Model list -->
              <div v-if="prov.models?.length" class="space-y-1">
                <div v-for="m in prov.models" :key="m.id" class="rounded-xl overflow-hidden"
                  style="border:1px solid rgba(255,255,255,0.04);">
                  <!-- Model row -->
                  <div class="flex items-center gap-3 px-3 py-2 transition-colors hover:bg-white/[0.02]">
                    <div class="w-1.5 h-1.5 rounded-full flex-shrink-0"
                      :style="m.enabled ? 'background:#00e5a0' : 'background:rgba(255,255,255,0.15)'" />
                    <div class="flex-1 min-w-0">
                      <div class="flex items-center gap-2 flex-wrap">
                        <span class="text-xs font-mono text-white/70">{{ m.model_alias }}</span>
                        <span v-if="m.model_name && m.model_name !== m.model_alias" class="text-xs text-white/40">{{ m.model_name }}</span>
                        <span v-if="m.model_alias!==m.model_id" class="text-xs text-white/25 font-mono">→ {{ m.model_id }}</span>
                        <span v-if="m.is_public" class="text-xs px-1.5 py-0.5 rounded-full"
                          style="background:rgba(251,191,36,0.1); color:#fbbf24; border:1px solid rgba(251,191,36,0.2);">公共</span>
                        <span v-if="m.test_status==='ok'" class="text-xs" style="color:#00e5a0;">✓</span>
                        <span v-else-if="m.test_status==='error'" class="text-xs" style="color:#fb7185;" :title="m.test_error">✗</span>
                      </div>
                      <!-- Capability chips + copy hint -->
                      <div class="flex items-center gap-1.5 mt-0.5 flex-wrap">
                        <code class="text-xs font-mono text-white/20 select-all">{{ m.model_alias }}@{{ prov.name }}</code>
                        <button @click="copyToClipboard(`${m.model_alias}@${prov.name}`, `pin_${m.id}`)"
                          class="p-0.5 rounded transition-colors" title="复制强制指定供应商格式"
                          style="color:rgba(255,255,255,0.2);"
                          @mouseover="$event.currentTarget.style.color='rgba(139,92,246,0.8)'"
                          @mouseout="$event.currentTarget.style.color='rgba(255,255,255,0.2)'">
                          <Check v-if="copiedKey===`pin_${m.id}`" class="w-3 h-3" style="color:#00e5a0;" />
                          <Copy v-else class="w-3 h-3" />
                        </button>
                        <template v-if="m.context_length">
                          <span class="text-xs text-white/20">·</span>
                          <span class="text-xs" style="color:rgba(0,212,255,0.5);">{{ Math.round(m.context_length/1000) }}K ctx</span>
                        </template>
                        <template v-if="m.supports_vision">
                          <span class="text-xs text-white/20">·</span>
                          <span class="text-xs" style="color:rgba(139,92,246,0.6);">👁 视觉</span>
                        </template>
                        <template v-if="m.supports_reasoning">
                          <span class="text-xs text-white/20">·</span>
                          <span class="text-xs" style="color:rgba(251,191,36,0.6);">🧠 推理</span>
                        </template>
                      </div>
                    </div>
                    <!-- Test result inline -->
                    <span v-if="modelTestResult[m.id] && !modelTestResult[m.id].loading"
                      class="text-xs font-semibold flex-shrink-0"
                      :style="modelTestResult[m.id].ok ? 'color:#00e5a0' : 'color:#fb7185'">
                      {{ modelTestResult[m.id].ok ? `✓ ${modelTestResult[m.id].msg}` : `✗ ${modelTestResult[m.id].msg}` }}
                    </span>
                    <!-- Actions -->
                    <div class="flex items-center gap-1 flex-shrink-0">
                      <button @click="openModelCapsEdit(m)"
                        class="p-1.5 rounded-lg text-xs transition-all"
                        :style="editModelId===m.id
                          ? 'color:rgba(0,212,255,0.8); background:rgba(0,212,255,0.08); border:1px solid rgba(0,212,255,0.15);'
                          : 'color:rgba(255,255,255,0.2); background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06);'"
                        title="编辑模型能力信息">
                        <Pencil class="w-3 h-3" />
                      </button>
                      <button @click="testModel(prov.id, m.id)" :disabled="modelTestResult[m.id]?.loading"
                        class="px-2 py-1 rounded-lg text-xs transition-all"
                        style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.07); color:rgba(255,255,255,0.35);">
                        {{ modelTestResult[m.id]?.loading ? '…' : '测试' }}
                      </button>
                      <button @click="toggleModelPublic(prov.id, m.id, m.is_public)"
                        class="px-2 py-1 rounded-lg text-xs transition-all"
                        :style="m.is_public
                          ? 'background:rgba(251,191,36,0.1); border:1px solid rgba(251,191,36,0.15); color:#fbbf24;'
                          : 'background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.07); color:rgba(255,255,255,0.25);'"
                        title="切换公共模型">
                        {{ m.is_public ? '公共' : '私有' }}
                      </button>
                      <button @click="toggleModel(prov.id, m.id, m.enabled)"
                        class="p-1.5 rounded-lg text-xs transition-all"
                        :style="m.enabled
                          ? 'color:rgba(0,229,160,0.6); background:rgba(0,229,160,0.06);'
                          : 'color:rgba(255,255,255,0.2);'"
                        title="启用/停用">
                        <Check v-if="m.enabled" class="w-3.5 h-3.5" />
                        <X v-else class="w-3.5 h-3.5" />
                      </button>
                      <button @click="deleteModel(prov.id, m.id)"
                        class="p-1.5 rounded-lg transition-all text-white/15 hover:text-red-400">
                        <Trash2 class="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <!-- Inline caps edit form -->
                  <div v-if="editModelId===m.id" class="px-3 pb-3 pt-0"
                    style="background:rgba(0,212,255,0.02); border-top:1px solid rgba(0,212,255,0.08);">
                    <p class="text-xs text-white/30 mb-2 mt-2">编辑模型能力信息</p>
                    <div class="grid grid-cols-2 gap-2 mb-2">
                      <div>
                        <label class="text-xs text-white/30 block mb-1">显示名称</label>
                        <input v-model="editModelForm.model_name" placeholder="可选，如 Qwen Coder Plus"
                          class="input-dark w-full px-2 py-1.5 rounded-lg text-xs" />
                      </div>
                      <div>
                        <label class="text-xs text-white/30 block mb-1">上下文窗口（tokens）</label>
                        <input v-model="editModelForm.context_length" type="number" placeholder="如 131072"
                          class="input-dark w-full px-2 py-1.5 rounded-lg text-xs font-mono" />
                      </div>
                      <div>
                        <label class="text-xs text-white/30 block mb-1">最大输出 tokens</label>
                        <input v-model="editModelForm.max_output_tokens" type="number" placeholder="如 8192"
                          class="input-dark w-full px-2 py-1.5 rounded-lg text-xs font-mono" />
                      </div>
                      <div>
                        <label class="text-xs text-white/30 block mb-1">最大输入 tokens</label>
                        <input v-model="editModelForm.max_prompt_tokens" type="number" placeholder="可选"
                          class="input-dark w-full px-2 py-1.5 rounded-lg text-xs font-mono" />
                      </div>
                    </div>
                    <div class="flex items-center gap-4 mb-3">
                      <label class="flex items-center gap-1.5 text-xs text-white/50 cursor-pointer">
                        <input type="checkbox" v-model="editModelForm.supports_tools" class="rounded" />
                        支持 Function Call
                      </label>
                      <label class="flex items-center gap-1.5 text-xs text-white/50 cursor-pointer">
                        <input type="checkbox" v-model="editModelForm.supports_vision" class="rounded" />
                        支持视觉（图片输入）
                      </label>
                      <label class="flex items-center gap-1.5 text-xs text-white/50 cursor-pointer">
                        <input type="checkbox" v-model="editModelForm.supports_reasoning" class="rounded" />
                        深度推理模式
                      </label>
                    </div>
                    <div class="flex gap-2">
                      <button @click="saveModelCaps(prov.id, m.id)"
                        class="px-3 py-1.5 rounded-lg text-xs font-semibold"
                        style="background:rgba(0,229,160,0.12); border:1px solid rgba(0,229,160,0.2); color:#00e5a0;">
                        保存
                      </button>
                      <button @click="editModelId=null"
                        class="px-3 py-1.5 rounded-lg text-xs text-white/30 hover:text-white/60"
                        style="border:1px solid rgba(255,255,255,0.07);">取消</button>
                    </div>
                  </div>
                </div>
              </div>
              <div v-else class="py-4 text-center text-xs text-white/20">
                暂无模型，点击「自动获取」或「手动添加」
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Backup tab -->
      <div v-if="activeTab==='backup'" class="p-4 sm:p-6 space-y-6">

        <!-- Config card -->
        <div class="rounded-2xl p-5 space-y-4" style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.06)">
          <div class="flex items-center gap-2">
            <Clock class="w-4 h-4" style="color:#a78bfa"/>
            <span class="text-sm font-semibold text-white/80">定时备份配置</span>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label class="flex items-center gap-3 cursor-pointer">
              <div class="relative inline-flex items-center">
                <input type="checkbox" v-model="backupConfig.enabled" class="sr-only peer"/>
                <div class="w-9 h-5 rounded-full transition-colors"
                  :style="backupConfig.enabled ? 'background:#00e5a0' : 'background:rgba(255,255,255,0.1)'"></div>
                <div class="absolute left-0.5 top-0.5 w-4 h-4 rounded-full bg-white transition-transform peer-checked:translate-x-4"></div>
              </div>
              <span class="text-sm font-medium transition-colors"
                :style="backupConfig.enabled ? 'color:#00e5a0' : 'color:rgba(255,255,255,0.35)'">
                {{ backupConfig.enabled ? '自动备份已开启' : '自动备份已关闭' }}
              </span>
            </label>
            <div class="flex items-center gap-2">
              <span class="text-xs text-white/40 whitespace-nowrap">每</span>
              <input type="number" v-model.number="backupConfig.interval_hours" min="0.5" max="168" step="0.5"
                class="w-20 rounded-lg px-2 py-1.5 text-sm text-white text-center outline-none"
                style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1)"/>
              <span class="text-xs text-white/40 whitespace-nowrap">小时备份一次</span>
            </div>
            <div class="flex items-center gap-2">
              <span class="text-xs text-white/40 whitespace-nowrap">最多保留</span>
              <input type="number" v-model.number="backupConfig.max_count" min="1" max="100"
                class="w-20 rounded-lg px-2 py-1.5 text-sm text-white text-center outline-none"
                style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1)"/>
              <span class="text-xs text-white/40 whitespace-nowrap">份</span>
            </div>
          </div>
          <button @click="saveBackupConfig" :disabled="backupConfigSaving"
            class="px-4 py-2 rounded-lg text-sm font-medium transition-colors flex items-center gap-2"
            style="background:rgba(167,139,250,0.15);color:#a78bfa;border:1px solid rgba(167,139,250,0.3)">
            <Loader2 v-if="backupConfigSaving" class="w-3.5 h-3.5 animate-spin"/>
            <Check v-else class="w-3.5 h-3.5"/>
            保存配置
          </button>
        </div>

        <!-- Manual backup -->
        <div class="rounded-2xl p-5 space-y-3" style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.06)">
          <div class="flex items-center gap-2">
            <Database class="w-4 h-4" style="color:#34d399"/>
            <span class="text-sm font-semibold text-white/80">立即备份</span>
          </div>
          <div class="flex gap-2">
            <input v-model="backupNote" placeholder="备注（可选）"
              class="flex-1 rounded-lg px-3 py-2 text-sm text-white placeholder-white/20 outline-none"
              style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.08)"/>
            <button @click="createBackup" :disabled="backupCreating"
              class="px-4 py-2 rounded-lg text-sm font-semibold flex items-center gap-2 transition-colors"
              style="background:rgba(52,211,153,0.15);color:#34d399;border:1px solid rgba(52,211,153,0.3)">
              <Loader2 v-if="backupCreating" class="w-3.5 h-3.5 animate-spin"/>
              <Database v-else class="w-3.5 h-3.5"/>
              {{ backupCreating ? '备份中...' : '立即备份' }}
            </button>
          </div>
        </div>

        <!-- Backup list -->
        <div class="rounded-2xl overflow-hidden" style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.06)">
          <div class="flex items-center justify-between px-5 py-3" style="border-bottom:1px solid rgba(255,255,255,0.04)">
            <span class="text-sm font-semibold text-white/70">备份列表</span>
            <button @click="loadBackups" class="text-white/30 hover:text-white/60 transition-colors">
              <RefreshCw class="w-3.5 h-3.5"/>
            </button>
          </div>

          <div v-if="backupLoading" class="flex justify-center py-10">
            <Loader2 class="w-5 h-5 animate-spin text-white/30"/>
          </div>

          <div v-else-if="!backups.length" class="flex flex-col items-center gap-2 py-10 text-white/25">
            <Database class="w-8 h-8 opacity-30"/>
            <span class="text-sm">暂无备份记录</span>
          </div>

          <div v-else class="divide-y" style="--tw-divide-opacity:1;border-color:rgba(255,255,255,0.04)">
            <div v-for="b in backups" :key="b.id"
              class="flex items-center gap-3 px-5 py-3 hover:bg-white/[0.02] transition-colors">
              <div class="flex-1 min-w-0">
                <div class="flex items-center gap-2 flex-wrap">
                  <span class="font-mono text-xs text-white/60 truncate max-w-xs">{{ b.filename }}</span>
                  <span class="shrink-0 text-xs px-1.5 py-0.5 rounded-full font-medium"
                    :style="`background:${triggerColor(b.trigger)}22;color:${triggerColor(b.trigger)};border:1px solid ${triggerColor(b.trigger)}44`">
                    {{ triggerLabel(b.trigger) }}
                  </span>
                  <span v-if="!b.exists" class="text-xs text-red-400 flex items-center gap-1">
                    <AlertTriangle class="w-3 h-3"/> 文件缺失
                  </span>
                </div>
                <div class="flex items-center gap-3 mt-0.5">
                  <span class="text-xs text-white/25">{{ dayjs(b.created_at * 1000).format('YYYY-MM-DD HH:mm:ss') }}</span>
                  <span class="text-xs text-white/25">{{ formatBytes(b.size_bytes) }}</span>
                  <span v-if="b.note" class="text-xs text-white/35 italic">{{ b.note }}</span>
                </div>
              </div>
              <div class="flex items-center gap-1 shrink-0">
                <button v-if="b.exists" @click="downloadBackup(b.id)" title="下载"
                  class="p-1.5 rounded-lg text-white/30 hover:text-blue-400 hover:bg-blue-400/10 transition-colors">
                  <Download class="w-3.5 h-3.5"/>
                </button>
                <button v-if="b.exists" @click="restoreBackup(b.id, b.filename)" :disabled="restoring===b.id" title="恢复"
                  class="p-1.5 rounded-lg transition-colors"
                  :class="restoring===b.id?'text-white/20':'text-white/30 hover:text-yellow-400 hover:bg-yellow-400/10'">
                  <Loader2 v-if="restoring===b.id" class="w-3.5 h-3.5 animate-spin"/>
                  <UploadCloud v-else class="w-3.5 h-3.5"/>
                </button>
                <button @click="deleteBackup(b.id, b.filename)" title="删除"
                  class="p-1.5 rounded-lg text-white/30 hover:text-red-400 hover:bg-red-400/10 transition-colors">
                  <Trash2 class="w-3.5 h-3.5"/>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Settings tab -->
      <div v-if="activeTab==='settings'" class="p-6 space-y-8 max-w-xl">

        <!-- Registration toggle -->
        <div>
          <h3 class="text-sm font-semibold text-white mb-1">用户注册</h3>
          <p class="text-xs text-white/30 mb-4">关闭后新用户将无法自助注册，登录页会显示提示。管理员仍可通过"用户管理"手动创建账号。</p>
          <div class="flex items-center gap-4 p-4 rounded-xl" style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.06);">
            <div class="flex-1">
              <p class="text-sm font-medium text-white/80">开放注册</p>
              <p class="text-xs text-white/30 mt-0.5">{{ sysSettings.allow_registration ? '当前允许新用户自助注册' : '当前已关闭注册，仅管理员可创建账号' }}</p>
            </div>
            <!-- Toggle switch -->
            <button @click="sysSettings.allow_registration = !sysSettings.allow_registration; saveSettings()"
              class="relative flex-shrink-0 w-12 h-6 rounded-full transition-all duration-300"
              :style="sysSettings.allow_registration
                ? 'background:rgba(0,212,255,0.3);border:1px solid rgba(0,212,255,0.4);'
                : 'background:rgba(255,255,255,0.08);border:1px solid rgba(255,255,255,0.12);'">
              <span class="absolute top-0.5 w-5 h-5 rounded-full transition-all duration-300 flex items-center justify-center"
                :style="sysSettings.allow_registration
                  ? 'left:calc(100% - 1.375rem);background:#00d4ff;box-shadow:0 0 8px rgba(0,212,255,0.6);'
                  : 'left:2px;background:rgba(255,255,255,0.25);'" />
            </button>
          </div>
        </div>

        <!-- Proxy config -->
        <div style="border-top:1px solid rgba(255,255,255,0.06);" class="pt-6">
          <h3 class="text-sm font-semibold text-white mb-1">网络代理</h3>
          <p class="text-xs text-white/30 mb-4">配置访问 GitHub Copilot API 时使用的 HTTPS 代理，支持 http://、https:// 和 socks5:// 格式。留空则直接连接。</p>
          <label class="block text-xs text-white/40 mb-1.5 font-medium">代理地址</label>
          <input v-model="sysSettings.https_proxy" type="text"
            placeholder="例：http://127.0.0.1:7890 或 socks5://127.0.0.1:1080"
            class="input-dark w-full px-4 py-2.5 rounded-xl text-sm font-mono" />
          <p class="text-xs text-white/20 mt-2">保存后代理立即对所有请求生效，无需重启服务。</p>
          <div class="flex gap-3 mt-4">
            <button @click="saveSettings" :disabled="settingsSaving"
              class="px-5 py-2.5 rounded-xl text-sm font-semibold transition-all"
              style="background:linear-gradient(135deg,#00d4ff22,#8b5cf622); border:1px solid rgba(0,212,255,0.25); color:#00d4ff;"
              :class="{'opacity-40 pointer-events-none':settingsSaving}">
              {{ settingsSaving ? '保存中…' : '保存配置' }}
            </button>
            <button @click="sysSettings.https_proxy=''" class="px-4 py-2.5 rounded-xl text-sm transition-all text-white/30 hover:text-white/60"
              style="border:1px solid rgba(255,255,255,0.06);">
              清除代理
            </button>
          </div>
        </div>

        <!-- Proxy connectivity test -->
        <div style="border-top:1px solid rgba(255,255,255,0.06);" class="pt-6">
          <h3 class="text-sm font-semibold text-white mb-1">连通性测试</h3>
          <p class="text-xs text-white/30 mb-4">通过当前代理配置发起 GET 请求，验证代理是否正常工作。</p>
          <div class="flex flex-col sm:flex-row gap-2">
            <input v-model="proxyTestUrl" type="text"
              class="input-dark flex-1 px-4 py-2.5 rounded-xl text-sm font-mono"
              placeholder="https://www.google.com" />
            <button @click="testProxy" :disabled="proxyTesting"
              class="px-5 py-2.5 rounded-xl text-sm font-semibold transition-all whitespace-nowrap w-full sm:w-auto"
              style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.1); color:rgba(255,255,255,0.6);"
              :class="{'opacity-40 pointer-events-none':proxyTesting}">
              {{ proxyTesting ? '测试中…' : '测试连通' }}
            </button>
          </div>
          <!-- Test result -->
          <Transition name="fade">
            <div v-if="proxyTestResult" class="mt-3 px-4 py-3 rounded-xl text-sm"
              :style="proxyTestResult.ok
                ? 'background:rgba(0,229,160,0.06); border:1px solid rgba(0,229,160,0.2);'
                : 'background:rgba(255,80,80,0.06); border:1px solid rgba(255,80,80,0.2);'">
              <div class="flex items-center gap-2 font-semibold"
                :style="proxyTestResult.ok ? 'color:#00e5a0' : 'color:#ff5050'">
                <span>{{ proxyTestResult.ok ? '✓ 连通' : '✗ 失败' }}</span>
                <span class="text-xs font-normal opacity-60">{{ proxyTestResult.latency_ms }}ms</span>
                <span v-if="proxyTestResult.status_code" class="text-xs font-normal opacity-60">HTTP {{ proxyTestResult.status_code }}</span>
              </div>
              <div v-if="proxyTestResult.error" class="text-xs mt-1 text-white/40 font-mono break-all">{{ proxyTestResult.error }}</div>
              <div class="text-xs mt-1 text-white/25">经由：{{ proxyTestResult.proxy }}</div>
            </div>
          </Transition>
        </div>

        <!-- Service control -->
        <div style="border-top:1px solid rgba(255,255,255,0.06);" class="pt-6">
          <h3 class="text-sm font-semibold text-white mb-1">服务控制</h3>
          <p class="text-xs text-white/30 mb-4">如遇异常状态可手动重启后端服务（仅 systemd 用户服务环境有效）。重启过程约 3–5 秒，期间服务短暂不可用。</p>
          <button @click="restartService" :disabled="restarting"
            class="px-5 py-2.5 rounded-xl text-sm font-semibold transition-all"
            style="background:rgba(255,100,60,0.1); border:1px solid rgba(255,100,60,0.3); color:#ff6440;"
            :class="{'opacity-40 pointer-events-none':restarting}">
            {{ restarting ? '重启中…' : '重启服务' }}
          </button>
        </div>

        <!-- Model list refresh -->
        <div style="border-top:1px solid rgba(255,255,255,0.06);" class="pt-6">
          <h3 class="text-sm font-semibold text-white mb-1">模型列表缓存</h3>
          <p class="text-xs text-white/30 mb-4">模型列表缓存 24 小时，添加新 Copilot 账号后如需立即更新可手动刷新。</p>
          <button @click="refreshModelsList" :disabled="modelsRefreshing"
            class="flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold transition-all"
            style="background:rgba(0,212,255,0.06); border:1px solid rgba(0,212,255,0.2); color:#00d4ff;"
            :class="{'opacity-40 pointer-events-none':modelsRefreshing}">
            <RefreshCw class="w-4 h-4" :class="{'animate-spin':modelsRefreshing}" />
            {{ modelsRefreshing ? '刷新中…' : '刷新模型列表' }}
          </button>
        </div>

      </div>

      <!-- Logs tab -->
      <div v-if="activeTab==='logs'" class="flex flex-col" style="height:600px;">
        <!-- Toolbar -->
        <div class="flex flex-wrap items-center gap-2 px-3 sm:px-4 py-2 sm:py-3"
          style="border-bottom:1px solid rgba(255,255,255,0.05);">
          <!-- Since filter -->
          <div class="flex items-center gap-1 rounded-lg overflow-hidden text-xs"
            style="border:1px solid rgba(255,255,255,0.08); background:rgba(255,255,255,0.03);">
            <span class="px-2.5 py-1.5 text-white/30 font-medium">时间</span>
            <button v-for="opt in [{v:'30min',l:'30分'},{v:'1h',l:'1h'},{v:'6h',l:'6h'},{v:'1d',l:'今天'},{v:'',l:'全部'}]"
              :key="opt.v"
              @click="logSince=opt.v; connectLogStream()"
              class="px-2 sm:px-3 py-1.5 font-semibold transition-all"
              :style="logSince===opt.v
                ? 'background:rgba(0,212,255,0.15); color:#00d4ff;'
                : 'color:rgba(255,255,255,0.3);'">
              {{ opt.l }}
            </button>
          </div>

          <!-- Level filter -->
          <div class="flex items-center gap-1 rounded-lg overflow-hidden text-xs"
            style="border:1px solid rgba(255,255,255,0.08); background:rgba(255,255,255,0.03);">
            <span class="px-2.5 py-1.5 text-white/30 font-medium">级别</span>
            <button v-for="opt in [{v:'',l:'全部'},{v:'ERROR',l:'错误'},{v:'WARNING',l:'警告'},{v:'INFO',l:'信息'}]"
              :key="opt.v"
              @click="logLevel=opt.v; connectLogStream()"
              class="px-2 sm:px-3 py-1.5 font-semibold transition-all"
              :style="logLevel===opt.v
                ? 'background:rgba(0,212,255,0.15); color:#00d4ff;'
                : 'color:rgba(255,255,255,0.3);'">
              {{ opt.l }}
            </button>
          </div>

          <!-- Right-side actions group -->
          <div class="flex items-center gap-2 ml-auto flex-shrink-0">

          <!-- Live indicator / loading -->
          <span class="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg"
            :class="_logEventSource ? 'live-indicator-live' : logsLoading ? 'live-indicator-loading' : 'live-indicator-off'">
            <span v-if="_logEventSource" class="w-1.5 h-1.5 rounded-full bg-current animate-pulse"></span>
            <span v-else-if="logsLoading" class="w-1.5 h-1.5 rounded-full bg-current"></span>
            {{ _logEventSource ? '实时' : logsLoading ? '加载中' : '已断开' }}
          </span>

          <!-- Auto scroll toggle -->
          <button @click="logAutoScroll=!logAutoScroll"
            class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
            :style="logAutoScroll
              ? 'background:rgba(0,212,255,0.12); border:1px solid rgba(0,212,255,0.25); color:#00d4ff;'
              : 'background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.3);'">
            <ChevronDown class="w-3.5 h-3.5" />自动滚动
          </button>

          <!-- Reconnect -->
          <button @click="connectLogStream"
            class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all"
            style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.1); color:rgba(255,255,255,0.5);">
            <RefreshCw class="w-3.5 h-3.5" :class="{'animate-spin':logsLoading}" />重连
          </button>

          <!-- Entry count badge -->
          <span class="text-xs px-2.5 py-1 rounded-lg font-mono"
            style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.06); color:rgba(255,255,255,0.25);">
            {{ logEntries.length }} 条
          </span>

          </div>
        </div>

        <!-- Error banner -->
        <div v-if="logsError" class="px-4 py-2 text-xs font-medium flex items-center gap-2"
          style="background:rgba(255,60,60,0.08); border-bottom:1px solid rgba(255,60,60,0.2); color:#ff6060;">
          <span>⚠ {{ logsError }}</span>
          <button @click="connectLogStream()" class="underline opacity-70 hover:opacity-100">重连</button>
        </div>

        <!-- Log body -->
        <div ref="logContainer"
          class="flex-1 overflow-y-auto font-mono text-xs"
          style="background:#090e1a; scrollbar-width:thin; scrollbar-color:rgba(255,255,255,0.1) transparent;">
          <!-- Empty / loading state -->
          <div v-if="logsLoading && !logEntries.length" class="flex flex-col items-center justify-center h-full gap-3 text-white/20">
            <RefreshCw class="w-8 h-8 animate-spin opacity-30" />
            <span>加载历史日志…</span>
          </div>
          <div v-else-if="!logsLoading && !logEntries.length && !_logEventSource" class="flex flex-col items-center justify-center h-full gap-3 text-white/20">
            <ScrollText class="w-10 h-10 opacity-20" />
            <span>暂无日志</span>
          </div>

          <!-- Log lines -->
          <div v-for="(entry, idx) in logEntries" :key="idx"
            class="flex items-start gap-0 hover:bg-white/[0.02] transition-colors group"
            :style="entry.level==='ERROR'||entry.level==='CRITICAL'
              ? 'background:rgba(255,60,60,0.04); border-left:2px solid rgba(255,60,60,0.3);'
              : entry.level==='WARNING'
                ? 'background:rgba(251,191,36,0.03); border-left:2px solid rgba(251,191,36,0.2);'
                : 'border-left:2px solid transparent;'">
            <!-- Timestamp -->
            <span class="shrink-0 px-3 py-2 text-white/20 w-36 leading-5 select-none">
              {{ fmtLogTs(entry.ts) }}
            </span>
            <!-- Level badge -->
            <span class="shrink-0 py-2 w-12 leading-5 font-bold text-center select-none"
              :style="{color: logStyle(entry.level).color}">
              {{ logStyle(entry.level).label }}
            </span>
            <!-- Message -->
            <span class="flex-1 py-2 pr-4 leading-5 break-all"
              :style="{color: entry.level==='DEBUG' ? 'rgba(255,255,255,0.25)' : 'rgba(255,255,255,0.75)'}">
              <!-- HTTP access log: colorize method / status code -->
              <template v-if="parseMsg(entry.msg).type==='http'">
                <span class="font-bold px-1.5 py-0.5 rounded text-xs mr-1"
                  :style="{background:'rgba(0,212,255,0.1)', color:'#00d4ff'}">
                  {{ parseMsg(entry.msg).method }}
                </span>
                <span class="text-white/50 mr-1">{{ parseMsg(entry.msg).path }}</span>
                <span class="font-bold px-1.5 py-0.5 rounded text-xs"
                  :style="{color: statusColor(parseMsg(entry.msg).status)}">
                  {{ parseMsg(entry.msg).status }}
                </span>
              </template>
              <template v-else>{{ entry.msg }}</template>
            </span>
          </div>
        </div>
      </div>

    </div>

  </div>

  <!-- Edit User Modal -->
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="editUser" class="fixed inset-0 z-50 flex items-center justify-center p-4"
        style="background:rgba(0,0,0,0.6); backdrop-filter:blur(8px);"
        @click.self="editUser=null">
        <div class="w-full max-w-md rounded-2xl p-6 space-y-5"
          style="background:rgba(15,24,41,0.98); border:1px solid rgba(255,255,255,0.1); box-shadow:0 24px 80px rgba(0,0,0,0.6);">
          <div class="flex items-center justify-between">
            <h3 class="text-lg font-bold text-white">编辑用户</h3>
            <button @click="editUser=null" class="p-1.5 rounded-lg transition-colors text-white/30 hover:text-white/70 hover:bg-white/05">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="space-y-4">
            <div>
              <label class="block text-xs text-white/40 mb-1.5 font-medium">用户名</label>
              <input v-model="editUser.username" type="text" class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1.5 font-medium">昵称</label>
              <input v-model="editUser.display_name" type="text" placeholder="留空则同用户名" class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
            </div>
            <div>
              <label class="block text-xs text-white/40 mb-1.5 font-medium">新密码（留空不修改）</label>
              <input v-model="editUser.password" type="password" placeholder="••••••••" class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
            </div>
          </div>
          <div class="flex gap-3 pt-1">
            <button @click="editUser=null" class="flex-1 py-2.5 rounded-xl text-sm font-medium transition-all text-white/40"
              style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.06);">
              取消
            </button>
            <button @click="saveEditUser" :disabled="editLoading"
              class="flex-1 py-2.5 rounded-xl text-sm font-semibold transition-all flex items-center justify-center gap-2"
              :class="editLoading ? 'opacity-40 pointer-events-none' : ''"
              style="background:linear-gradient(135deg,#00d4ff,#0099cc); color:#000;">
              <Check class="w-4 h-4" v-if="!editLoading" />
              <span>{{ editLoading ? '保存中…' : '保存' }}</span>
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>

</template>

<style scoped>
.modal-enter-active, .modal-leave-active { transition: opacity 0.2s, transform 0.2s; }
.modal-enter-from, .modal-leave-to { opacity: 0; }
.modal-enter-from .rounded-2xl, .modal-leave-to .rounded-2xl { transform: scale(0.95) translateY(8px); }

.live-indicator-live {
  background: rgba(0,229,160,0.08);
  border: 1px solid rgba(0,229,160,0.2);
  color: #00e5a0;
}
.live-indicator-loading {
  background: rgba(0,212,255,0.08);
  border: 1px solid rgba(0,212,255,0.15);
  color: #00d4ff;
}
.live-indicator-off {
  background: rgba(255,255,255,0.03);
  border: 1px solid rgba(255,255,255,0.08);
  color: rgba(255,255,255,0.3);
}
</style>
