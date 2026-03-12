<script setup>
import { ref, computed, onMounted, watch, nextTick } from 'vue'
import { Copy, CheckCircle2, ChevronDown, ChevronRight, Lock, Globe, Shield, Key, Activity, Users, Cpu, Zap, GitBranch, Layers, RefreshCw, Link } from 'lucide-vue-next'
import { useToast } from '@/composables/useToast.js'
import { copyText } from '@/composables/useClipboard.js'
import * as api from '@/api/index.js'
import { useAuthStore } from '@/stores/auth.js'

const auth = useAuthStore()
const { success, error: toastError } = useToast()

// ── 快速接入 Key（已登录用户）─────────────────────────────────────────────────
const quickKey = ref(sessionStorage.getItem('hub_docs_apikey') || '')
const quickKeyCreating = ref(false)
const quickKeyRevealed = ref(!!sessionStorage.getItem('hub_docs_apikey'))

const effectiveApiKey = computed(() => quickKey.value || 'lab-sk-...')
const displayApiKey = computed(() => {
  if (!quickKey.value) return 'lab-sk-...'
  if (quickKeyRevealed.value) return quickKey.value
  return quickKey.value.substring(0, 12) + '•'.repeat(16)
})

async function createQuickKey() {
  if (!auth.isLoggedIn) return
  quickKeyCreating.value = true
  try {
    const r = await api.createApiKey({ name: '文档配置向导' })
    quickKey.value = r.data.api_key
    quickKeyRevealed.value = true
    sessionStorage.setItem('hub_docs_apikey', r.data.api_key)
    success('API Key 已创建并自动填入所有配置')
  } catch (e) {
    const msg = e?.response?.data?.detail || '创建失败'
    toastError(msg)
  } finally { quickKeyCreating.value = false }
}

function clearQuickKey() {
  quickKey.value = ''
  quickKeyRevealed.value = false
  sessionStorage.removeItem('hub_docs_apikey')
}
// ── 安装脚本远程链接 ─────────────────────────────────────────────────────────────
const installUrlLoading = ref({})

async function copyInstallUrl(tool) {
  if (!quickKey.value) { toastError('请先生成配置 Key'); return }
  const k = `install_url_${tool}`
  installUrlLoading.value[k] = true
  try {
    const r = await api.signInstallToken(quickKey.value)
    const token = encodeURIComponent(r.data.token)
    const url = `${window.location.origin}/install/${tool}.sh?token=${token}`
    const cmd = `curl -fsSL "${url}" | bash`
    await copyText(cmd)
    copied.value[k] = true
    setTimeout(() => { copied.value[k] = false }, 3000)
    success('一键安装命令已复制（24h 有效）')
  } catch (e) {
    toastError('获取链接失败，请重试')
  } finally {
    installUrlLoading.value[k] = false
  }
}

// ── 一键安装脚本展开状态 ────────────────────────────────────────────────────────
const showScript = ref({})

// Claude Code 一键安装脚本
const claudeCodeInstallScript = computed(() => `#!/bin/bash
# Claude Code 一键安装与配置脚本（由实验室 Copilot Hub 生成）
set -e

BASE_URL="${baseUrl.value}"
API_KEY="${effectiveApiKey.value}"

echo "🔧 正在安装 Claude Code..."

OS="\$(uname -s)"

# ── 安装（优先 curl 官方脚本，备用 npm）──────────────────────────────────────
if curl -fsSL https://claude.ai/install.sh | bash; then
  echo "✅ Claude Code 安装完成（官方脚本）"
elif command -v npm &>/dev/null; then
  echo "🔄 官方脚本不可用，尝试 npm..."
  npm install -g @anthropic-ai/claude-code
elif [[ "\$OS" == "Darwin" ]]; then
  if command -v brew &>/dev/null; then
    brew install --cask claude-code
  else
    echo "🍺 正在安装 Homebrew..."
    /bin/bash -c "\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    brew install --cask claude-code
  fi
else
  echo "❌ 无法自动安装，请访问 https://claude.ai/install.sh 手动安装"
  exit 1
fi

# ── 自动将 ~/.local/bin 加入 PATH（去重写入）────────────────────────────────
_add_path_if_missing() {
  local rc_file="\$1"
  local export_line='export PATH="\$HOME/.local/bin:\$PATH"'
  if [[ -f "\$rc_file" ]] && grep -qF '.local/bin' "\$rc_file"; then
    return  # 已配置，跳过
  fi
  echo "" >> "\$rc_file"
  echo "# Added by Copilot Hub install script" >> "\$rc_file"
  echo "\$export_line" >> "\$rc_file"
  echo "📌 已写入 \$rc_file"
}

if [[ "\$OS" != "Darwin" ]]; then  # macOS 通常已正确配置 PATH
  [[ -f ~/.bashrc ]] && _add_path_if_missing ~/.bashrc
  [[ -f ~/.zshrc  ]] && _add_path_if_missing ~/.zshrc
  export PATH="\$HOME/.local/bin:\$PATH"  # 当前 session 立即生效
fi

# ── 写入代理配置 ────────────────────────────────────────────────────────────
echo "📝 正在写入配置..."
mkdir -p ~/.claude
cat > ~/.claude/settings.json <<'SETTINGS_EOF'
{
  "env": {
    "ANTHROPIC_BASE_URL": "${baseUrl.value}",
    "ANTHROPIC_AUTH_TOKEN": "${effectiveApiKey.value}"
  }
}
SETTINGS_EOF

echo ""
echo "🎉 配置完成！进入项目目录执行 'claude' 即可使用。"
echo "   首次启动时选择 Skip 跳过 Anthropic 登录即可。"`)

// OpenCode 一键安装脚本
const openCodeInstallScript = computed(() => `#!/bin/bash
# OpenCode 一键安装与配置脚本（由实验室 Copilot Hub 生成）
set -e

BASE_URL="${baseUrl.value}/v1"
API_KEY="${effectiveApiKey.value}"

echo "🔧 正在安装 OpenCode..."

# 检查 Node.js / npm
if ! command -v npm &>/dev/null; then
  echo "❌ 未找到 npm，请先安装 Node.js (https://nodejs.org)"
  exit 1
fi

npm install -g opencode-ai

echo "✅ OpenCode 安装完成"
echo "📝 正在写入配置..."

mkdir -p ~/.config/opencode
cat > ~/.config/opencode/opencode.json <<EOF
{
  "\\$schema": "https://opencode.ai/config.json",
  "provider": {
    "lab": {
      "npm": "@ai-sdk/openai-compatible",
      "options": {
        "apiKey": "${effectiveApiKey.value}",
        "baseURL": "${baseUrl.value}/v1"
      },
      "models": {
        "claude-sonnet-4.6": { "name": "Claude Sonnet 4.6" },
        "claude-opus-4.6": { "name": "Claude Opus 4.6" },
        "gpt-5.3-codex": { "name": "GPT-5.3-Codex" },
        "glm-5": { "name": "GLM-5" },
        "qwen3.5-plus": { "name": "Qwen3.5 Plus" },
        "MiniMax-2.5": { "name": "MiniMax 2.5" }
      }
    }
  },
  "model": "lab/claude-sonnet-4.6"
}
EOF

echo ""
echo "🎉 OpenCode 配置完成！执行 'opencode' 即可使用。"
echo "   默认使用 claude-sonnet-4.6，可通过 /model 命令切换模型。"`)

// OpenCode config.json string
const openCodeConfig = computed(() => `{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "lab": {
      "npm": "@ai-sdk/openai-compatible",
      "options": {
        "apiKey": "${effectiveApiKey.value}",
        "baseURL": "${baseUrl.value}/v1"
      },
      "models": {
        "claude-sonnet-4.6": { "name": "Claude Sonnet 4.6" },
        "claude-opus-4.6": { "name": "Claude Opus 4.6" },
        "gpt-5.3-codex": { "name": "GPT-5.3-Codex" },
        "glm-5": { "name": "GLM-5" },
        "qwen3.5-plus": { "name": "Qwen3.5 Plus" },
        "MiniMax-2.5": { "name": "MiniMax 2.5" }
      }
    }
  },
  "model": "lab/claude-sonnet-4.6"
}`)

const copied = ref({})
async function copy(key, text) {
  try {
    await copyText(text)
    copied.value[key] = true; setTimeout(() => copied.value[key] = false, 2000)
    success('已复制')
  } catch { toastError('复制失败，请手动复制') }
}

const baseUrl = computed(() => window.location.origin)

function copyVscJson() {
  const text = `"github.copilot.chat.customOAIModels": [
  {
    "modelId": "lab-gpt4o",
    "modelName": "gpt-4o",
    "baseUrl": "${baseUrl.value}/v1",
    "apiKey": "${effectiveApiKey.value}"
  }
]`
  copy('vsc_json', text)
}

function copyCcsUrl() { copy('ccs_url', baseUrl.value) }

function copyOaiCopilotJson() {
  const text = `"oaicopilot.baseUrl": "${baseUrl.value}/v1",
"oaicopilot.apiKey": "${effectiveApiKey.value}",
"oaicopilot.models": [
  {
    "id": "claude-sonnet-4.6",
    "owned_by": "Anthropic",
    "displayName": "Claude Sonnet 4.6",
    "context_length": 128000,
    "max_tokens": 32000,
    "vision": true,
    "family": "Claude Sonnet",
    "apiMode": "openai"
  },
  {
    "id": "gpt-4o",
    "owned_by": "OpenAI",
    "displayName": "GPT-4o",
    "context_length": 128000,
    "max_tokens": 16384,
    "vision": true,
    "family": "GPT-4o",
    "apiMode": "openai"
  }
]`
  copy('oai_copilot_json', text)
}

// 根据模型 ID 推断 oaicopilot settings.json 的合理默认配置
function modelToOaiConfig(id) {
  const low = id.toLowerCase()
  let owned_by = 'GitHub Copilot', family = id, ctx = 128000, max = 16384, vision = false, apiMode = 'openai', reasoning = false
  if (low.includes('claude')) {
    owned_by = 'Anthropic'
    family = low.includes('opus') ? 'Claude Opus' : low.includes('haiku') ? 'Claude Haiku' : 'Claude Sonnet'
    ctx = 200000; max = 32000; vision = true
    reasoning = low.includes('3-7') || low.includes('3.7') || low.includes('4-')
  } else if (low.includes('gpt-4o') || low.includes('gpt4o')) {
    owned_by = 'OpenAI'; family = 'GPT-4o'; ctx = 128000; max = 16384; vision = true
  } else if (low.includes('gpt-4') || low.includes('gpt4')) {
    owned_by = 'OpenAI'; family = 'GPT-4'; ctx = 128000; max = 8192; vision = low.includes('vision') || low.includes('4.5')
  } else if (low.includes('gpt-3')) {
    owned_by = 'OpenAI'; family = 'GPT-3.5'; ctx = 16384; max = 4096
  } else if (low.includes('o1') || low.includes('o3') || low.includes('o4')) {
    owned_by = 'OpenAI'; family = low.startsWith('o1') ? 'o1' : low.startsWith('o3') ? 'o3' : 'o4'
    ctx = 200000; max = 32768; reasoning = true
  } else if (low.includes('gemini')) {
    owned_by = 'Google'; family = low.includes('pro') ? 'Gemini Pro' : 'Gemini'; ctx = 1000000; max = 8192; vision = true
  } else if (low.includes('minimax') || low.includes('mini-max')) {
    owned_by = 'MiniMax'; family = 'MiniMax'; ctx = 245760; max = 8192; vision = true
  }
  const displayName = id.split('/').pop().replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
  const cfg = { id, owned_by, displayName, context_length: ctx, max_tokens: max, vision, family, apiMode }
  if (reasoning) cfg.reasoning = { enabled: true }
  return cfg
}

function copyModelJson(id) {
  const info = modelsInfo.value[id]
  let cfg
  if (info) {
    const low = id.toLowerCase()
    const reasoning = info.supports_reasoning || low.includes('o1') || low.includes('o3') || low.includes('o4')
    const displayName = info.name || id.split('/').pop().replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
    cfg = {
      id,
      owned_by: info.vendor || 'GitHub Copilot',
      displayName,
      context_length: info.context_window || 128000,
      max_tokens: info.max_output_tokens || 16384,
      vision: info.supports_vision || false,
      family: info.name?.replace(/\s+\d[\d.]*$/, '') || id,
      apiMode: 'openai',
    }
    if (reasoning) cfg.reasoning = { enabled: true }
  } else {
    cfg = modelToOaiConfig(id)
  }
  copy('model_json_' + id, JSON.stringify(cfg, null, 2))
}

// ── 模型列表（结构化，带 localStorage 缓存，24h TTL）────────────────────────
const _MODELS_CACHE_KEY = 'hub_models_cache'
const _MODELS_CACHE_TTL = 24 * 60 * 60 * 1000  // 24 hours
const _MODELS_INFO_KEY = 'hub_models_info_cache'

const chatModels = ref([])
const embeddingModels = ref([])
const modelsLoading = ref(true)
const modelsInfo = ref({})       // id -> rich info object
const hoveredModel = ref(null)   // for tooltip
const tooltipStyle = ref({})

onMounted(async () => {
  nextTick(() => initSectionObserver())
  // 先从 localStorage 读取缓存
  try {
    const raw = localStorage.getItem(_MODELS_CACHE_KEY)
    if (raw) {
      const { data, ts } = JSON.parse(raw)
      if (Date.now() - ts < _MODELS_CACHE_TTL) {
        chatModels.value = data.chat || []
        embeddingModels.value = data.embedding || []
        modelsLoading.value = false
        // 后台静默刷新
        _fetchModels(true)
        return
      }
    }
  } catch {}
  await _fetchModels(false)
})

async function _fetchModels(silent = false) {
  try {
    const res = await api.getAvailableModels()
    const data = res.data || {}
    // 兼容旧格式 {models:[]} 和新格式 {chat:[], embedding:[], all:[]}
    if (Array.isArray(data.chat)) {
      chatModels.value = data.chat
      embeddingModels.value = data.embedding || []
    } else if (Array.isArray(data.all)) {
      chatModels.value = data.all.filter(m => !m.includes('embed'))
      embeddingModels.value = data.all.filter(m => m.includes('embed'))
    } else {
      const list = (data.models || []).map(m => m.id || m).filter(Boolean)
      chatModels.value = list.filter(m => !m.includes('embed'))
      embeddingModels.value = list.filter(m => m.includes('embed'))
    }
    localStorage.setItem(_MODELS_CACHE_KEY, JSON.stringify({
      data: { chat: chatModels.value, embedding: embeddingModels.value },
      ts: Date.now()
    }))
    // Fetch rich info in background
    _fetchModelsInfo()
  } catch {} finally { if (!silent) modelsLoading.value = false }
}

async function _fetchModelsInfo() {
  try {
    const raw = localStorage.getItem(_MODELS_INFO_KEY)
    if (raw) {
      const { data, ts } = JSON.parse(raw)
      if (Date.now() - ts < _MODELS_CACHE_TTL) {
        modelsInfo.value = data; return
      }
    }
    const res = await api.getModelsInfo()
    const map = {}
    for (const m of (res.data?.models || [])) map[m.id] = m
    modelsInfo.value = map
    localStorage.setItem(_MODELS_INFO_KEY, JSON.stringify({ data: map, ts: Date.now() }))
  } catch {}
}

function fmtTokens(n) {
  if (!n) return '?'
  if (n >= 1000) return (n / 1000).toFixed(0) + 'K'
  return String(n)
}

const vendorColor = {
  'Anthropic': '#e07b54',
  'OpenAI': '#10a37f',
  'Azure OpenAI': '#0078d4',
  'Google': '#4285f4',
  'xAI': '#a855f7',
}

function modelVendorColor(id) {
  const info = modelsInfo.value[id]
  if (!info) return 'rgba(255,255,255,0.3)'
  return vendorColor[info.vendor] || 'rgba(255,255,255,0.3)'
}

function showModelTooltip(e, modelId) {
  hoveredModel.value = modelId
  const rect = e.currentTarget.getBoundingClientRect()
  tooltipStyle.value = {
    position: 'fixed',
    left: Math.min(rect.left, window.innerWidth - 220) + 'px',
    top: (rect.bottom + 6) + 'px',
    zIndex: 9999,
  }
}

// model spec table toggle
const showModelTable = ref(false)
const defaultChatModels = ['gpt-4o', 'gpt-4.5', 'claude-sonnet-4.5', 'claude-opus-4.5', 'o1', 'o3-mini']
const defaultEmbedModels = ['text-embedding-3-small', 'text-embedding-3-large']
const effectiveChatModels = computed(() => chatModels.value.length ? chatModels.value : defaultChatModels)
const effectiveEmbedModels = computed(() => embeddingModels.value.length ? embeddingModels.value : defaultEmbedModels)
const effectiveFirstModel = computed(() => effectiveChatModels.value[0] || 'gpt-4o')

const sections = computed(() => [
  {
    id: 'openai', title: 'OpenAI Chat Completions', tag: '兼容',
    tagStyle: 'color:#00e5a0; background:rgba(0,229,160,0.08); border:1px solid rgba(0,229,160,0.2);',
    endpoint: 'POST /v1/chat/completions',
    desc: '完全兼容 OpenAI Chat Completions API，可直接将 base_url 替换为本服务地址，无需修改任何其他代码。支持流式（stream: true）和非流式响应。支持图片输入（base64 格式，不支持外部 URL）。',
    curl: (base) => `curl ${base}/v1/chat/completions \\
  -H "Authorization: Bearer ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -d '{
  "model": "${effectiveFirstModel.value}",
  "messages": [{"role": "user", "content": [
    {"type": "text", "text": "这张图片是什么颜色？"},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64,<BASE64>"}}
  ]}]
}'`,
    python: (base) => `from openai import OpenAI
import base64

client = OpenAI(
    base_url="${base}/v1",
    api_key="${effectiveApiKey.value}",
)
# 读取图片并转 base64
with open("image.png", "rb") as f:
    img_b64 = base64.b64encode(f.read()).decode()

resp = client.chat.completions.create(
    model="${effectiveFirstModel.value}",
    messages=[{"role": "user", "content": [
        {"type": "text", "text": "这张图片是什么颜色？"},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
    ]}],
)
print(resp.choices[0].message.content)`,
    models: effectiveChatModels.value,
  },
  {
    id: 'responses', title: 'OpenAI Responses API', tag: '支持',
    tagStyle: 'color:#00d4ff; background:rgba(0,212,255,0.08); border:1px solid rgba(0,212,255,0.2);',
    endpoint: 'POST /v1/responses',
    desc: '兼容 OpenAI 最新 Responses API（2025）格式，使用 input 字段传入内容，返回 output 数组格式。支持流式和图片输入（base64 格式）。',
    note: 'input 字段可为字符串，或包含 input_text / input_image content block 的数组。图片使用 type:"input_image" 加 image_url 字段（data:image/png;base64,...）。max_output_tokens 对应 Chat API 的 max_tokens。',
    curl: (base) => `curl ${base}/v1/responses \\
  -H "Authorization: Bearer ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"${effectiveFirstModel.value}","input":"你好，请自我介绍"}'`,
    python: (base) => `from openai import OpenAI

client = OpenAI(
    base_url="${base}/v1",
    api_key="${effectiveApiKey.value}",
)
resp = client.responses.create(
    model="${effectiveFirstModel.value}",
    input="你好，请自我介绍",
)
print(resp.output_text)`,
    models: effectiveChatModels.value,
  },
  {
    id: 'anthropic', title: 'Anthropic Messages', tag: '转换',
    tagStyle: 'color:#8b5cf6; background:rgba(139,92,246,0.08); border:1px solid rgba(139,92,246,0.2);',
    endpoint: 'POST /v1/messages',
    desc: '兼容 Anthropic Messages API 格式，内部自动转换请求调用 Copilot 后端，支持流式和非流式响应及图片输入。返回标准 Anthropic 格式。支持所有模型（gpt-* 和 claude-*）。',
    note: '模型名自动规范化：支持 Anthropic 官方格式（如 claude-sonnet-4-5-20251001、claude-3-5-sonnet-20241022）和 Copilot 格式（如 claude-sonnet-4.5），系统会自动转换，无需手动指定 Copilot 内部名称。图片输入使用标准 Anthropic image source 格式，支持 base64 类型。',
    curl: (base) => `curl ${base}/v1/messages \\
  -H "x-api-key: ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -H "anthropic-version: 2023-06-01" \\
  -d '{
  "model": "claude-sonnet-4.5",
  "max_tokens": 1024,
  "messages": [{"role":"user","content":[
    {"type":"text","text":"这张图片是什么颜色？"},
    {"type":"image","source":{"type":"base64","media_type":"image/png","data":"<BASE64>"}}
  ]}]
}'`,
    python: (base) => `import anthropic

client = anthropic.Anthropic(
    base_url="${base}",
    api_key="${effectiveApiKey.value}",
)
msg = client.messages.create(
    model="claude-sonnet-4.5",
    max_tokens=1024,
    messages=[{"role":"user","content":"你好"}],
)
print(msg.content[0].text)`,
    models: effectiveChatModels.value,
  },
  {
    id: 'embeddings', title: 'Embeddings 向量嵌入', tag: '兼容',
    tagStyle: 'color:#00e5a0; background:rgba(0,229,160,0.08); border:1px solid rgba(0,229,160,0.2);',
    endpoint: 'POST /v1/embeddings',
    desc: '兼容 OpenAI Embeddings API，将文本转换为向量表示，可用于语义搜索、相似度计算等场景。',
    curl: (base) => `curl ${base}/v1/embeddings \\
  -H "Authorization: Bearer ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"text-embedding-3-small","input":"你好，世界"}'`,
    python: (base) => `from openai import OpenAI

client = OpenAI(
    base_url="${base}/v1",
    api_key="${effectiveApiKey.value}",
)
resp = client.embeddings.create(
    model="text-embedding-3-small",
    input="你好，世界",
)
print(resp.data[0].embedding[:5])  # 向量前5维`,
    models: effectiveEmbedModels.value,
  },
  {
    id: 'pinned', title: '强制指定供应商', tag: '高级',
    tagStyle: 'color:#a78bfa; background:rgba(139,92,246,0.08); border:1px solid rgba(139,92,246,0.2);',
    endpoint: 'model@ProviderName',
    desc: '在模型名末尾加 @供应商名 可强制将请求路由到指定供应商，完全绕过优先级负载均衡。使用 @Copilot 可强制路由到 GitHub Copilot 账号池。适用于：供应商量大但无法自动获取用量、需要测试某个特定供应商、手动控制流量分配等场景。',
    note: '供应商名区分大小写与空格，需与管理面板中显示的名称完全一致。@Copilot 是内置关键字，始终路由到 GitHub Copilot 池。若指定名称不存在或已停用，系统会自动降级到正常负载均衡，不会报错。',
    curl: (base) => `# 正常请求（走优先级负载均衡）
curl ${base}/v1/chat/completions \\
  -H "Authorization: Bearer ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"gpt-5.3","messages":[{"role":"user","content":"Hi"}]}'

# 强制路由到 CodexManager 供应商（@后为供应商名）
curl ${base}/v1/chat/completions \\
  -H "Authorization: Bearer ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"gpt-5.3@CodexManager","messages":[{"role":"user","content":"Hi"}]}'

# 强制路由到 GitHub Copilot 池（@Copilot 为内置关键字）
curl ${base}/v1/chat/completions \\
  -H "Authorization: Bearer ${effectiveApiKey.value}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"gpt-4o@Copilot","messages":[{"role":"user","content":"Hi"}]}'`,
    python: (base) => `from openai import OpenAI

client = OpenAI(
    base_url="${base}/v1",
    api_key="${effectiveApiKey.value}",
)

# 正常请求（走优先级负载均衡）
resp = client.chat.completions.create(
    model="gpt-5.3",
    messages=[{"role": "user", "content": "Hi"}],
)

# 强制路由到指定供应商，在模型名后加 @供应商名
resp = client.chat.completions.create(
    model="gpt-5.3@CodexManager",   # 强制使用 CodexManager 供应商
    messages=[{"role": "user", "content": "Hi"}],
)

# 强制路由到 GitHub Copilot 池（@Copilot 为内置关键字）
resp = client.chat.completions.create(
    model="gpt-4o@Copilot",         # 强制使用 GitHub Copilot 池
    messages=[{"role": "user", "content": "Hi"}],
)
print(resp.choices[0].message.content)`,
    models: [],
  },
])

const tab = ref({})
const open = ref({})
watch(sections, (secs) => {
  secs.forEach(s => {
    if (!(s.id in tab.value)) tab.value[s.id] = 'curl'
    if (!(s.id in open.value)) open.value[s.id] = window.innerWidth >= 640
  })
}, { immediate: true })

// ── Full API Reference ──────────────────────────────────────────────────────

const refOpen = ref({})
const refGroups = [
  {
    id: 'proxy', icon: Cpu, label: 'AI 代理', color: '#00e5a0',
    desc: '需要 Authorization: Bearer lab-sk-... 或 x-api-key: lab-sk-...。⚠️ 使用者必须已向账号池添加至少一个 GitHub Copilot 账号，否则返回 403（no_github_account）',
    badge: 'API Key',
    badgeStyle: 'color:#00e5a0; background:rgba(0,229,160,0.1); border:1px solid rgba(0,229,160,0.2);',
    routes: [
      { method: 'GET',  path: '/v1/models',           desc: '获取所有可用模型列表（OpenAI 格式）' },
      { method: 'POST', path: '/v1/chat/completions', desc: 'OpenAI Chat Completions，支持 stream / stream_options.include_usage / developer 角色 / max_completion_tokens。codex 系列模型自动路由到 Copilot /responses 端点并转换格式' },
      { method: 'POST', path: '/v1/responses',        desc: 'OpenAI Responses API（2025）格式。codex 系列模型（gpt-5.x-codex 等）自动路由到 Copilot /responses 端点；其他模型内部转换为 Chat Completions 再回包' },
      { method: 'POST', path: '/v1/messages',         desc: 'Anthropic Messages API 兼容（tools / tool_choice / stream / thinking / images）。模型名自动规范化：Anthropic 官方格式（claude-haiku-4-5-20251001）和 Copilot 格式（claude-haiku-4.5）均可使用' },
      { method: 'POST', path: '/v1/embeddings',       desc: '文本向量嵌入' },
    ],
  },
  {
    id: 'user', icon: Users, label: '用户认证', color: '#00d4ff',
    desc: '注册、登录、个人信息管理',
    badge: '公开',
    badgeStyle: 'color:#00d4ff; background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2);',
    routes: [
      { method: 'POST',  path: '/auth/user/register',  desc: '注册新账户', body: '{ username, password }', resp: '{ user_id, username, session_token }' },
      { method: 'POST',  path: '/auth/user/login',     desc: '用户名密码登录', body: '{ username, password }', resp: '{ user_id, username, session_token }' },
      { method: 'GET',   path: '/auth/user/me',             desc: '获取当前登录用户信息', auth: 'session', resp: '{ user_id, username, is_admin, ... }' },
      { method: 'GET',   path: '/auth/user/account-status', desc: '检查当前用户是否已向账号池贡献 GitHub 账号', auth: 'session', resp: '{ has_github_account, count }' },
      { method: 'POST',  path: '/auth/user/logout',         desc: '退出登录，销毁 Session', auth: 'session' },
      { method: 'PATCH', path: '/auth/user/profile',        desc: '更新用户名或密码', auth: 'session', body: '{ username?, password? }' },
    ],
  },
  {
    id: 'copilot', icon: Key, label: 'Copilot 账号', color: '#f59e0b',
    desc: '绑定 GitHub Copilot 账号（GitHub Device Flow）',
    badge: 'Session',
    badgeStyle: 'color:#f59e0b; background:rgba(245,158,11,0.1); border:1px solid rgba(245,158,11,0.2);',
    routes: [
      { method: 'POST',   path: '/auth/device/start',                desc: '发起 GitHub Device Flow，获取 user_code 和 verification_uri', auth: 'session', resp: '{ device_code, user_code, verification_uri, interval }' },
      { method: 'GET',    path: '/auth/device/poll/{device_code}',   desc: '轮询 Device Flow 授权状态', auth: 'session', resp: '{ status: pending|success|error, github_login? }' },
      { method: 'GET',    path: '/auth/accounts',                    desc: '获取当前用户绑定的 Copilot 账号列表', auth: 'session' },
      { method: 'DELETE', path: '/auth/accounts/{id}',               desc: '停用账号（保留记录，从代理池移除）', auth: 'session' },
      { method: 'DELETE', path: '/auth/accounts/{id}/permanent',     desc: '永久删除账号及所有关联数据', auth: 'session' },
      { method: 'POST',   path: '/auth/accounts/{id}/enable',        desc: '重新启用已停用的账号', auth: 'session' },
    ],
  },
  {
    id: 'keys', icon: Lock, label: 'API Key 管理', color: '#a78bfa',
    desc: '创建、查询、重置、停用 API Key',
    badge: 'Session',
    badgeStyle: 'color:#a78bfa; background:rgba(167,139,250,0.1); border:1px solid rgba(167,139,250,0.2);',
    routes: [
      { method: 'POST',   path: '/keys/create',        desc: '创建新 API Key', auth: 'session', body: '{ name?, expire_days? }', resp: '{ api_key, key_id, key_prefix, expires_at }' },
      { method: 'GET',    path: '/keys/me',             desc: '获取当前用户所有 API Key 列表', auth: 'session' },
      { method: 'POST',   path: '/keys/{id}/reset',    desc: '重置 API Key（生成新 key，旧 key 立即失效）', auth: 'session', resp: '{ api_key, key_id, key_prefix }' },
      { method: 'POST',   path: '/keys/{id}/disable',  desc: '停用 API Key', auth: 'session' },
      { method: 'POST',   path: '/keys/{id}/enable',   desc: '启用已停用的 API Key', auth: 'session' },
      { method: 'GET',    path: '/keys/{id}/stats',    desc: '查询指定 Key 的用量统计（按天）', auth: 'session', params: 'days=14', resp: '{ total_calls, total_tokens, daily: [{date,requests,tokens}] }' },
      { method: 'DELETE', path: '/keys/{id}',          desc: '永久删除 API Key', auth: 'session' },
    ],
  },
  {
    id: 'dashboard', icon: Activity, label: '用量统计', color: '#fb923c',
    desc: '查询 Copilot 账号用量、用户用量及趋势',
    badge: 'Session',
    badgeStyle: 'color:#fb923c; background:rgba(251,146,60,0.1); border:1px solid rgba(251,146,60,0.2);',
    routes: [
      { method: 'GET', path: '/dashboard/accounts/usage',       desc: '查询所有 Copilot 账号在 GitHub 侧的剩余配额（实时，较慢）', auth: 'session' },
      { method: 'GET', path: '/dashboard/users/usage',          desc: '查询所有用户在本系统的调用量（来自本地 DB）', auth: 'session' },
      { method: 'GET', path: '/dashboard/accounts/local-usage', desc: '查询各 Copilot 账号在本系统的调用量统计', auth: 'session' },
      { method: 'GET', path: '/dashboard/trends/daily',         desc: '获取近 N 天全局调用量趋势', auth: 'session', params: 'days=14' },
      { method: 'GET', path: '/dashboard/summary',              desc: '获取系统汇总信息：账号数、用户数、总调用量等', auth: 'session' },
      { method: 'GET', path: '/hub/models',                     desc: '获取可用模型列表（无需认证，供前端使用）', badge2: '公开' },
    ],
  },
  {
    id: 'admin', icon: Shield, label: '管理员', color: '#f43f5e',
    desc: '需要管理员权限（is_admin=true）',
    badge: 'Admin',
    badgeStyle: 'color:#f43f5e; background:rgba(244,63,94,0.1); border:1px solid rgba(244,63,94,0.2);',
    routes: [
      { method: 'GET',    path: '/admin/users',                   desc: '获取所有用户列表', auth: 'admin' },
      { method: 'PATCH',  path: '/admin/users/{id}',              desc: '修改用户信息（用户名、密码、管理员状态）', auth: 'admin' },
      { method: 'POST',   path: '/admin/users/{id}/toggle-admin', desc: '切换用户的管理员权限', auth: 'admin' },
      { method: 'DELETE', path: '/admin/users/{id}',              desc: '删除用户及其所有数据', auth: 'admin' },
      { method: 'GET',    path: '/admin/keys',                    desc: '获取所有用户的 API Key 列表', auth: 'admin' },
      { method: 'DELETE', path: '/admin/keys/{id}',               desc: '删除任意 API Key', auth: 'admin' },
      { method: 'GET',    path: '/admin/accounts',                desc: '获取所有 Copilot 账号及状态', auth: 'admin' },
      { method: 'DELETE', path: '/admin/accounts/{id}',           desc: '管理员强制删除 Copilot 账号', auth: 'admin' },
      { method: 'POST',   path: '/admin/accounts/{id}/test',      desc: '测试指定 Copilot 账号连通性（临时获取 Token 验证）', auth: 'admin', resp: '{ ok, model_count, latency_ms }' },
      { method: 'GET',    path: '/admin/settings',                desc: '获取系统配置（当前代理地址等）', auth: 'admin', resp: '{ https_proxy }' },
      { method: 'PUT',    path: '/admin/settings',                desc: '更新系统配置，代理立即对所有请求生效（无需重启）', auth: 'admin', body: '{ https_proxy }' },
      { method: 'POST',   path: '/admin/settings/test-proxy',     desc: '通过当前代理测试目标地址连通性', auth: 'admin', params: 'url=https://www.google.com', resp: '{ ok, status_code, latency_ms, proxy }' },
      { method: 'POST',   path: '/admin/restart',                 desc: '重启 systemd 用户服务（copilot-hub）', auth: 'admin', resp: '{ ok, message }' },
      { method: 'GET',    path: '/admin/logs/stream',              desc: 'SSE 流式日志：先推送历史记录，再实时跟踪新日志（journalctl -f）。通过 token query param 鉴权（管理员）', auth: 'admin', params: 'token=<session_token>&since=1h&level=ERROR&lines=200', resp: 'text/event-stream — data: {ts,level,msg}\\n\\n | data: {"type":"history_end"}\\n\\n | : heartbeat' },
    ],
  },
]

refGroups.forEach(g => { refOpen.value[g.id] = true })

const methodColor = {
  GET:    { bg: 'rgba(0,229,160,0.1)', border: 'rgba(0,229,160,0.25)', text: '#00e5a0' },
  POST:   { bg: 'rgba(0,212,255,0.1)', border: 'rgba(0,212,255,0.25)', text: '#00d4ff' },
  PATCH:  { bg: 'rgba(251,191,36,0.1)', border: 'rgba(251,191,36,0.25)', text: '#fbbf24' },
  DELETE: { bg: 'rgba(244,63,94,0.1)', border: 'rgba(244,63,94,0.25)', text: '#f43f5e' },
}

// ── 页面内 Tab ───────────────────────────────────────────────────────────────
const docTabs = [
  { id: 'tools',      label: '工具集成', icon: GitBranch },
  { id: 'quickstart', label: '快速接入', icon: Zap },
  { id: 'apiref',     label: 'API 参考', icon: Globe },
  { id: 'arch',       label: '系统架构', icon: Layers },
]
const activeDocTab = ref('tools')
// ── 快捷目录侧边栏 ─────────────────────────────────────────────────────────────
const tabTocItems = {
  tools: [
    { id: 'sec-myinfo',      emoji: '🔑', label: '我的接入信息' },
    { id: 'sec-claude-code', emoji: '⚡', label: 'Claude Code' },
    { id: 'sec-opencode',    emoji: '🟢', label: 'OpenCode' },
    { id: 'sec-cherry',      emoji: '🍒', label: 'Cherry Studio' },
    { id: 'sec-ccswitch',    emoji: '🔀', label: 'CC-Switch' },
    { id: 'sec-vscode',      emoji: '🔌', label: 'VS Code + Copilot' },
    { id: 'sec-other',       emoji: '🖥️', label: '其他客户端' },
  ],
  quickstart: [
    { id: 'sec-qs-info',       emoji: '🔗', label: '接入信息' },
    { id: 'sec-qs-openai',     emoji: '💬', label: 'Chat Completions' },
    { id: 'sec-qs-responses',  emoji: '📝', label: 'Responses API' },
    { id: 'sec-qs-anthropic',  emoji: '🧠', label: 'Anthropic Messages' },
    { id: 'sec-qs-embeddings', emoji: '📊', label: 'Embeddings' },
    { id: 'sec-qs-pinned',     emoji: '📌', label: '强制指定供应商' },
  ],
  apiref: [
    { id: 'sec-ref-proxy',     emoji: '🤖', label: 'AI 代理' },
    { id: 'sec-ref-user',      emoji: '👤', label: '用户认证' },
    { id: 'sec-ref-copilot',   emoji: '🔑', label: 'Copilot 账号' },
    { id: 'sec-ref-keys',      emoji: '🔐', label: 'API Key 管理' },
    { id: 'sec-ref-dashboard', emoji: '📊', label: '用量统计' },
    { id: 'sec-ref-admin',     emoji: '🛡️', label: '管理员' },
  ],
  arch: [
    { id: 'sec-arch-flow',     emoji: '⚡', label: '请求链路' },
    { id: 'sec-arch-lb',       emoji: '⚖️', label: '负载均衡' },
    { id: 'sec-arch-cache',    emoji: '💾', label: '缓存层' },
    { id: 'sec-arch-security', emoji: '🛡️', label: '安全设计' },
  ],
}

const activeSection = ref('')
let _sectionObserver = null
const contentEl = ref(null)  // the scrollable content div

function scrollToSection(id) {
  const el = document.getElementById(id)
  if (el) {
    // scroll within the content div, not window
    el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    activeSection.value = id
  }
}

function initSectionObserver() {
  if (_sectionObserver) { _sectionObserver.disconnect(); _sectionObserver = null }
  const items = tabTocItems[activeDocTab.value] || []
  if (!items.length) return
  if (items.length) activeSection.value = items[0].id
  _sectionObserver = new IntersectionObserver((entries) => {
    let best = null
    entries.forEach(e => {
      if (e.isIntersecting) {
        if (!best || e.boundingClientRect.top < best.boundingClientRect.top) best = e
      }
    })
    if (best) activeSection.value = best.target.id
  }, { root: contentEl.value, rootMargin: '-5% 0px -65% 0px', threshold: 0 })
  nextTick(() => {
    items.forEach(item => {
      const el = document.getElementById(item.id)
      if (el) _sectionObserver.observe(el)
    })
  })
}

watch(activeDocTab, () => { activeSection.value = ''; nextTick(initSectionObserver) })

</script>

<template>
  <!-- Full viewport-height flex column: header fixed, only content scrolls -->
  <div class="flex flex-col min-w-0 animate-fade-in h-[calc(100svh-7rem)] lg:h-[calc(100svh-5rem)]" style="overflow-x:clip">

    <!-- Header -->
    <div class="flex items-start justify-between flex-shrink-0 mb-4">
      <div>
        <h1 class="text-2xl lg:text-3xl font-bold text-white tracking-tight">使用文档</h1>
        <p class="text-white/30 text-sm mt-1">AI 代理接口兼容 OpenAI / Anthropic SDK，接入方式及完整 API 参考</p>
      </div>
    </div>

    <!-- Tab Bar -->
    <div class="flex-shrink-0 flex gap-1 p-1.5 rounded-2xl overflow-x-auto max-w-full mb-4" style="background:rgba(8,13,24,0.9); border:1px solid rgba(255,255,255,0.07); scrollbar-width:none; -webkit-overflow-scrolling:touch;">
      <button
        v-for="t in docTabs" :key="t.id"
        @click="activeDocTab = t.id"
        class="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold transition-all whitespace-nowrap flex-shrink-0"
        :style="activeDocTab === t.id
          ? 'background:rgba(0,229,160,0.12); color:#00e5a0; border:1px solid rgba(0,229,160,0.2);'
          : 'color:rgba(255,255,255,0.3); border:1px solid transparent;'"
        @mouseover="e => { if(activeDocTab!==t.id) e.currentTarget.style.color='rgba(255,255,255,0.6)' }"
        @mouseout="e  => { if(activeDocTab!==t.id) e.currentTarget.style.color='rgba(255,255,255,0.3)' }">
        <component :is="t.icon" class="w-4 h-4 flex-shrink-0" />
        {{ t.label }}
      </button>
    </div>

    <!-- Content area: sidebar + scrollable content -->
    <div class="flex-1 flex gap-5 overflow-hidden min-h-0">
      <!-- Unified TOC sidebar: updates for active tab -->
      <nav class="hidden xl:flex flex-col w-44 flex-shrink-0 overflow-y-auto" style="scrollbar-width:none;">
        <div class="rounded-2xl py-3" style="background:rgba(8,13,24,0.85); border:1px solid rgba(255,255,255,0.07);">
          <p class="text-[10px] text-white/20 uppercase tracking-widest font-semibold px-3 mb-2 pb-2" style="border-bottom:1px solid rgba(255,255,255,0.05);">本页导航</p>
          <div class="px-1.5 space-y-0.5">
            <a v-for="item in (tabTocItems[activeDocTab] || [])" :key="item.id"
              href="#" @click.prevent="scrollToSection(item.id)"
              class="flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs transition-all cursor-pointer select-none"
              :style="activeSection === item.id
                ? 'color:#00e5a0; background:rgba(0,229,160,0.08);'
                : 'color:rgba(255,255,255,0.28);'"
              @mouseover="e => { if(activeSection!==item.id) e.currentTarget.style.color='rgba(255,255,255,0.55)' }"
              @mouseout="e => { if(activeSection!==item.id) e.currentTarget.style.color='rgba(255,255,255,0.28)' }">
              <span class="text-base leading-none w-5 flex-shrink-0 text-center">{{ item.emoji }}</span>
              <span class="truncate leading-tight">{{ item.label }}</span>
            </a>
          </div>
        </div>
      </nav>

      <!-- Scrollable content area -->
      <div ref="contentEl" class="flex-1 min-w-0 overflow-y-auto" style="scrollbar-gutter:stable; scroll-padding-top: 8px;">

        <!-- ════════ TAB: 快速接入 ════════ -->
        <div v-if="activeDocTab === 'quickstart'" class="space-y-5 pb-8">

        <!-- Connection info card -->
      <div class="rounded-2xl p-4 sm:p-6" style="background:#080d18; border:1px solid rgba(255,255,255,0.06);">
        <p class="text-xs text-white/20 uppercase tracking-widest font-medium mb-4">接入信息</p>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-5">
          <div>
            <p class="text-xs text-white/20 uppercase tracking-widest mb-2">AI 代理 Base URL</p>
            <div class="flex items-center gap-2.5 min-w-0">
              <code class="text-sm font-mono break-all min-w-0 flex-1" style="color:#00e5a0;">{{ baseUrl }}/v1</code>
              <button @click="copy('base', baseUrl+'/v1')" class="text-white/20 hover:text-white/60 transition-colors p-1.5">
                <CheckCircle2 v-if="copied['base']" class="w-4 h-4" style="color:#00e5a0;" />
                <Copy v-else class="w-4 h-4" />
              </button>
            </div>
          </div>
          <div>
            <p class="text-xs text-white/20 uppercase tracking-widest mb-2">AI 代理认证</p>
            <code class="text-sm font-mono break-all" style="color:#00d4ff;">Authorization: Bearer {{ effectiveApiKey }}</code>
          </div>
          <div>
            <p class="text-xs text-white/20 uppercase tracking-widest mb-2">管理接口认证</p>
            <code class="text-sm font-mono break-all" style="color:#a78bfa;">X-Session-Token: hub-sess-...</code>
          </div>
        </div>
      </div>

      <!-- Token计算说明 -->
      <div class="rounded-2xl p-4 sm:p-5 flex gap-3 sm:gap-4" style="background:rgba(251,191,36,0.04); border:1px solid rgba(251,191,36,0.12);">
        <span class="text-lg mt-0.5 flex-shrink-0">💡</span>
        <div class="space-y-1.5 min-w-0">
          <p class="text-sm font-semibold text-white/60">Token 计算说明</p>
          <p class="text-sm text-white/35 leading-relaxed">
            用量统计中：<span style="color:#fbbf24;" class="font-mono">prompt_tokens</span> = 输入 token 数（含上下文/系统提示），
            <span style="color:#00d4ff;" class="font-mono">completion_tokens</span> = 模型生成的输出 token 数，
            <span style="color:#00e5a0;" class="font-mono">total_tokens</span> = 二者之和（若 API 未返回则自动补算）。
            日用量表 <span class="font-mono text-white/50">usage_daily</span> 按本地时区日期聚合，
            全量明细存于 <span class="font-mono text-white/50">usage_records</span>。
          </p>
        </div>
      </div>

      <!-- AI Proxy sections (with code examples) -->
      <div v-for="s in sections" :key="s.id" :id="'sec-qs-'+s.id" class="rounded-2xl overflow-hidden"
        style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">

        <button class="w-full px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-2 sm:gap-3.5 transition-colors text-left"
          style="border-bottom:1px solid transparent;"
          :style="open[s.id] ? 'border-bottom-color:rgba(255,255,255,0.05)' : ''"
          @click="open[s.id]=!open[s.id]"
          @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.02)'"
          @mouseout="$event.currentTarget.style.background=''">
          <span class="text-xs px-2.5 py-1.5 rounded-lg font-bold" :style="s.tagStyle">{{ s.tag }}</span>
          <span class="font-semibold text-base text-white/80">{{ s.title }}</span>
          <code class="text-xs font-mono text-white/25 ml-1 hidden sm:inline">{{ s.endpoint }}</code>
          <component :is="open[s.id] ? ChevronDown : ChevronRight" class="w-4 h-4 text-white/20 ml-auto flex-shrink-0" />
        </button>

        <div v-show="open[s.id]" class="px-4 sm:px-6 pb-5 sm:pb-6 pt-4 sm:pt-5 space-y-5">
          <p class="text-sm text-white/50 leading-relaxed">{{ s.desc }}</p>

          <div v-if="s.note" class="flex gap-3 rounded-xl px-5 py-4"
            style="background:rgba(251,191,36,0.05); border:1px solid rgba(251,191,36,0.15);">
            <span class="text-sm">💡</span>
            <p class="text-sm text-white/40">{{ s.note }}</p>
          </div>

          <div v-if="s.models" class="space-y-2.5">
            <p class="text-xs text-white/20 uppercase tracking-widest font-medium">支持的模型</p>
            <div class="flex flex-wrap gap-2">
              <code v-for="m in s.models" :key="m"
                class="text-xs font-mono px-3 py-1.5 rounded-lg transition-colors cursor-default"
                style="background:rgba(0,212,255,0.06); color:#00d4ff; border:1px solid rgba(0,212,255,0.15);"
                @mouseover="$event.currentTarget.style.background='rgba(0,212,255,0.12)'"
                @mouseout="$event.currentTarget.style.background='rgba(0,212,255,0.06)'">{{ m }}</code>
            </div>
          </div>

          <div class="space-y-3">
            <div class="flex gap-0.5 w-fit rounded-xl p-1.5" style="background:rgba(0,0,0,0.3); border:1px solid rgba(255,255,255,0.06);">
              <button v-for="t in [{k:'curl',l:'cURL'},{k:'python',l:'Python SDK'}]" :key="t.k"
                @click="tab[s.id]=t.k"
                class="px-4 py-1.5 text-xs font-semibold rounded-lg transition-all"
                :style="tab[s.id]===t.k
                  ? 'background:rgba(255,255,255,0.08); color:rgba(255,255,255,0.9);'
                  : 'color:rgba(255,255,255,0.3);'">
                {{ t.l }}
              </button>
            </div>

            <div class="relative w-full min-w-0">
              <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-5 overflow-x-auto leading-relaxed w-full"
                style="background:rgba(0,0,0,0.4); border:1px solid rgba(255,255,255,0.06); color:#8ba3c7;">{{ tab[s.id]==='curl' ? s.curl(baseUrl) : s.python(baseUrl) }}</pre>
              <button class="absolute top-3.5 right-3.5 p-2 rounded-lg transition-all"
                style="background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.08);"
                @click="copy(s.id+'_'+tab[s.id], tab[s.id]==='curl' ? s.curl(baseUrl) : s.python(baseUrl))"
                @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.1)'"
                @mouseout="$event.currentTarget.style.background='rgba(255,255,255,0.05)'">
                <CheckCircle2 v-if="copied[s.id+'_'+tab[s.id]]" class="w-4 h-4" style="color:#00e5a0;" />
                <Copy v-else class="w-4 h-4 text-white/30" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Provider pinning tip -->
      <div id="sec-qs-pinned" class="rounded-2xl p-4 sm:p-5 flex gap-3 sm:gap-4" style="background:rgba(139,92,246,0.04); border:1px solid rgba(139,92,246,0.15);">
        <span class="text-lg mt-0.5 flex-shrink-0">📌</span>
        <div class="space-y-2 min-w-0">
          <p class="text-sm font-semibold" style="color:#a78bfa;">强制指定供应商 <code class="text-xs font-mono px-1.5 py-0.5 rounded" style="background:rgba(139,92,246,0.12); color:#c4b5fd;">model@供应商名</code></p>
          <p class="text-sm text-white/35 leading-relaxed">
            在模型名末尾加 <code class="font-mono text-white/60">@供应商名</code> 可绕过优先级负载均衡，强制使用指定供应商。
            例如 <code class="font-mono" style="color:#a78bfa;">gpt-5.3@CodexManager</code>、<code class="font-mono" style="color:#a78bfa;">claude-sonnet-4.6@Minimax Coding Plan</code>。
            使用 <code class="font-mono" style="color:#00e5a0;">gpt-4o@Copilot</code> 可强制路由到 GitHub Copilot 账号池（内置关键字）。
            供应商名需与管理面板中一致。
          </p>
        </div>
      </div>
        </div>

        <!-- ════════ TAB: 工具集成 ════════ -->
        <div v-else-if="activeDocTab === 'tools'" class="space-y-5 pb-8">

        <!-- ── 我的接入信息（已登录用户快速配置）────────────────────────────────── -->
        <div id="sec-myinfo" class="rounded-2xl p-4 sm:p-5" :style="auth.isLoggedIn
          ? 'background:linear-gradient(135deg,rgba(0,229,160,0.06) 0%,rgba(0,212,255,0.04) 100%); border:1px solid rgba(0,229,160,0.2);'
          : 'background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.07);'">

          <div class="flex items-center gap-3 mb-4">
            <span class="text-lg">🔑</span>
            <div class="flex-1 min-w-0">
              <p class="font-semibold text-white/85 text-sm">我的接入信息</p>
              <p class="text-xs text-white/30 mt-0.5">{{ auth.isLoggedIn ? '生成配置 Key，下方所有代码示例自动填入' : '登录后可一键生成配置 Key，所有示例自动填入真实值' }}</p>
            </div>
            <!-- 已有 key：显示/隐藏 + 清除 -->
            <div v-if="quickKey" class="flex items-center gap-2 flex-shrink-0">
              <button @click="quickKeyRevealed=!quickKeyRevealed"
                class="text-xs px-2.5 py-1 rounded-lg transition-all"
                style="background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.1); color:rgba(255,255,255,0.4);">
                {{ quickKeyRevealed ? '隐藏' : '显示' }}
              </button>
              <button @click="clearQuickKey()"
                class="text-xs px-2.5 py-1 rounded-lg transition-all"
                style="background:rgba(244,63,94,0.08); border:1px solid rgba(244,63,94,0.2); color:#f43f5e;">
                清除
              </button>
            </div>
          </div>

          <!-- 未登录提示 -->
          <div v-if="!auth.isLoggedIn" class="flex items-center gap-3 rounded-xl px-4 py-3"
            style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.07);">
            <span class="text-sm">👆</span>
            <p class="text-xs text-white/40">请先登录本系统，即可在此一键生成配置 Key，所有工具的代码示例将自动替换为你的真实 Key。</p>
          </div>

          <!-- 已登录但无 key：生成按钮 -->
          <div v-else-if="!quickKey" class="flex flex-col sm:flex-row items-start sm:items-center gap-3">
            <p class="text-sm text-white/50 flex-1">点击右侧按钮为你创建一个专用的配置 Key，生成后所有代码示例将自动填入你的 Key。</p>
            <button @click="createQuickKey()" :disabled="quickKeyCreating"
              class="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold transition-all flex-shrink-0 disabled:opacity-50"
              style="background:rgba(0,229,160,0.15); border:1px solid rgba(0,229,160,0.35); color:#00e5a0;">
              <RefreshCw v-if="quickKeyCreating" class="w-4 h-4 animate-spin" />
              <Key v-else class="w-4 h-4" />
              {{ quickKeyCreating ? '创建中…' : '一键生成配置 Key' }}
            </button>
          </div>

          <!-- 已有 key：显示接入信息 -->
          <div v-else class="space-y-3">
            <!-- 接入地址行 -->
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div class="rounded-xl px-4 py-3" style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.06);">
                <p class="text-[10px] text-white/25 uppercase tracking-widest mb-1.5">Base URL</p>
                <div class="flex items-center gap-2">
                  <code class="text-xs font-mono text-green-400 flex-1 min-w-0 break-all">{{ baseUrl }}/v1</code>
                  <button @click="copy('qi_url', baseUrl+'/v1')" class="text-white/20 hover:text-white/60 transition-colors flex-shrink-0">
                    <CheckCircle2 v-if="copied['qi_url']" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                    <Copy v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
              <div class="rounded-xl px-4 py-3" style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.06);">
                <p class="text-[10px] text-white/25 uppercase tracking-widest mb-1.5">API Key</p>
                <div class="flex items-center gap-2">
                  <code class="text-xs font-mono text-cyan-400 flex-1 min-w-0 break-all">{{ displayApiKey }}</code>
                  <button @click="copy('qi_key', quickKey)" class="text-white/20 hover:text-white/60 transition-colors flex-shrink-0">
                    <CheckCircle2 v-if="copied['qi_key']" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                    <Copy v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
            <!-- 快捷一键复制按钮组 -->
            <div class="flex flex-wrap gap-2">
              <button @click="copy('qi_cc', `export ANTHROPIC_BASE_URL=${baseUrl}\nexport ANTHROPIC_AUTH_TOKEN=${effectiveApiKey}`)"
                class="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-all"
                :style="copied['qi_cc'] ? 'background:rgba(0,229,160,0.15);border:1px solid rgba(0,229,160,0.3);color:#00e5a0;' : 'background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);color:rgba(255,255,255,0.5);'">
                <CheckCircle2 v-if="copied['qi_cc']" class="w-3 h-3" /><Copy v-else class="w-3 h-3" />
                Claude Code 环境变量
              </button>
              <button @click="copy('qi_cs', `${baseUrl}/v1`)"
                class="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-all"
                :style="copied['qi_cs'] ? 'background:rgba(0,229,160,0.15);border:1px solid rgba(0,229,160,0.3);color:#00e5a0;' : 'background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);color:rgba(255,255,255,0.5);'">
                <CheckCircle2 v-if="copied['qi_cs']" class="w-3 h-3" /><Copy v-else class="w-3 h-3" />
                Cherry Studio Base URL
              </button>
              <button @click="copy('qi_ccset', JSON.stringify({env:{ANTHROPIC_BASE_URL:baseUrl,ANTHROPIC_AUTH_TOKEN:effectiveApiKey}}, null, 2))"
                class="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-all"
                :style="copied['qi_ccset'] ? 'background:rgba(0,229,160,0.15);border:1px solid rgba(0,229,160,0.3);color:#00e5a0;' : 'background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);color:rgba(255,255,255,0.5);'">
                <CheckCircle2 v-if="copied['qi_ccset']" class="w-3 h-3" /><Copy v-else class="w-3 h-3" />
                Claude settings.json
              </button>
            </div>
            <p class="text-[11px] text-white/20">⚠ 此 Key 仅在本页面会话中可见，关闭页面后将不再显示完整 Key。请妥善保存或前往「API Keys」页面管理。</p>
          </div>
        </div>

        <!-- ── Claude Code ──────────────────────────────────────────────────── -->
        <div id="sec-claude-code" class="rounded-2xl overflow-hidden" style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
          <div class="px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-3 sm:gap-4" style="border-bottom:1px solid rgba(255,255,255,0.05);">
            <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(251,146,60,0.1); border:1px solid rgba(251,146,60,0.2);">
              <span class="text-base">⚡</span>
            </div>
            <div class="min-w-0">
              <p class="font-semibold text-white/85 text-sm sm:text-base">Claude Code</p>
              <p class="text-xs text-white/30 mt-0.5">Anthropic 官方终端编程助手，支持 macOS / Linux / Windows</p>
            </div>
            <a href="https://code.claude.com/docs/zh-CN/overview" target="_blank"
              class="ml-auto flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full font-semibold flex-shrink-0 hover:opacity-80 transition-opacity"
              style="color:#fb923c; background:rgba(251,146,60,0.1); border:1px solid rgba(251,146,60,0.2);">
              官方文档 ↗
            </a>
          </div>
          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-5">

            <!-- 一键安装脚本 (macOS/Linux) -->
            <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(251,146,60,0.2); background:rgba(251,146,60,0.03);">
              <div class="flex items-center gap-2 px-4 py-3">
                <span class="text-sm">🚀</span>
                <span class="text-sm font-semibold flex-1 min-w-0" style="color:#fb923c;">一键安装脚本（macOS / Linux）</span>
                <!-- 复制脚本地址 -->
                <button v-if="quickKey" @click="copyInstallUrl('claude-code')" :disabled="installUrlLoading['install_url_claude-code']"
                  class="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg transition-all font-semibold flex-shrink-0 disabled:opacity-50"
                  :style="copied['install_url_claude-code'] ? 'background:rgba(0,229,160,0.15);border:1px solid rgba(0,229,160,0.3);color:#00e5a0;' : 'background:rgba(251,146,60,0.12);border:1px solid rgba(251,146,60,0.25);color:#fb923c;'">
                  <RefreshCw v-if="installUrlLoading['install_url_claude-code']" class="w-3 h-3 animate-spin" />
                  <CheckCircle2 v-else-if="copied['install_url_claude-code']" class="w-3 h-3" />
                  <Link v-else class="w-3 h-3" />
                  {{ copied['install_url_claude-code'] ? '已复制' : '复制脚本地址' }}
                </button>
                <span v-else class="text-xs text-white/20 flex-shrink-0">生成 Key 后可用</span>
                <!-- 展开/折叠 -->
                <button @click="showScript['cc']=!showScript['cc']" class="p-1 rounded-lg hover:bg-white/5 flex-shrink-0 transition-colors">
                  <component :is="showScript['cc'] ? ChevronDown : ChevronRight" class="w-4 h-4" style="color:rgba(251,146,60,0.6);" />
                </button>
              </div>
              <div v-if="showScript['cc']" class="px-4 pb-4 space-y-3">
                <p class="text-xs text-white/35">复制下方脚本，粘贴到终端执行，即可自动完成安装 + 写入配置，无需任何其他操作。</p>
                <div class="relative">
                  <pre class="text-xs font-mono rounded-xl p-4 overflow-x-auto leading-relaxed w-full max-h-72" style="background:rgba(0,0,0,0.5); color:#8ba3c7; border:1px solid rgba(255,255,255,0.06);">{{ claudeCodeInstallScript }}</pre>
                  <button @click="copy('cc_script', claudeCodeInstallScript)"
                    class="absolute top-3 right-3 flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg transition-all font-semibold"
                    :style="copied['cc_script'] ? 'background:rgba(0,229,160,0.2);border:1px solid rgba(0,229,160,0.4);color:#00e5a0;' : 'background:rgba(255,255,255,0.07);border:1px solid rgba(255,255,255,0.12);color:rgba(255,255,255,0.5);'">
                    <CheckCircle2 v-if="copied['cc_script']" class="w-3 h-3" />
                    <Copy v-else class="w-3 h-3" />
                    {{ copied['cc_script'] ? '已复制' : '复制脚本' }}
                  </button>
                </div>
                <p class="text-[11px] text-white/20">⚠ 脚本中含有你的 API Key，请勿分享给他人。适用于 macOS 和 Linux/WSL 环境。</p>
              </div>
            </div>


            <!-- 第一步：安装 -->
            <div>
              <div class="flex items-center gap-2 mb-3">
                <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold" style="background:rgba(251,146,60,0.2); color:#fb923c;">1</span>
                <p class="text-sm font-semibold text-white/70">安装 Claude Code</p>
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div v-for="p in [
                  { label: 'macOS / Linux / WSL', cmd: 'curl -fsSL https://claude.ai/install.sh | bash' },
                  { label: 'macOS (Homebrew)', cmd: 'brew install --cask claude-code' },
                  { label: 'Windows PowerShell', cmd: 'irm https://claude.ai/install.ps1 | iex' },
                ]" :key="p.label" class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.07);">
                  <p class="px-3 py-2 text-[10px] text-white/30 font-medium tracking-wide" style="background:rgba(0,0,0,0.3); border-bottom:1px solid rgba(255,255,255,0.05);">{{ p.label }}</p>
                  <div class="relative">
                    <pre class="text-xs font-mono p-3 overflow-x-auto w-full" style="color:#8ba3c7;">{{ p.cmd }}</pre>
                    <button @click="copy('cc_install_'+p.label, p.cmd)"
                      class="absolute top-2 right-2 p-1.5 rounded-lg transition-all"
                      style="background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.08);">
                      <CheckCircle2 v-if="copied['cc_install_'+p.label]" class="w-3 h-3" style="color:#00e5a0;" />
                      <Copy v-else class="w-3 h-3 text-white/30" />
                    </button>
                  </div>
                </div>
              </div>
              <p class="text-xs text-white/25 mt-2">也可在 VS Code / Cursor 扩展市场搜索 <code class="font-mono" style="color:rgba(255,255,255,0.45);">Claude Code</code> 安装编辑器插件版本。</p>
            </div>

            <!-- 第二步：配置环境变量 -->
            <div>
              <div class="flex items-center gap-2 mb-3">
                <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold" style="background:rgba(251,146,60,0.2); color:#fb923c;">2</span>
                <p class="text-sm font-semibold text-white/70">配置代理（二选一）</p>
              </div>

              <!-- 方式 A：环境变量 -->
              <div class="space-y-2">
                <div class="flex items-center justify-between">
                  <p class="text-xs text-white/25 uppercase tracking-widest font-medium">方式 A：Shell 环境变量（推荐，写入 ~/.bashrc 或 ~/.zshrc）</p>
                  <button @click="copy('cc_env', `export ANTHROPIC_BASE_URL=${baseUrl}\nexport ANTHROPIC_AUTH_TOKEN=${effectiveApiKey}`)"
                    class="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg transition-all flex-shrink-0 ml-2"
                    :style="copied['cc_env'] ? 'background:rgba(0,229,160,0.12);border:1px solid rgba(0,229,160,0.25);color:#00e5a0;' : 'background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);color:rgba(255,255,255,0.35);'">
                    <CheckCircle2 v-if="copied['cc_env']" class="w-3 h-3" />
                    <Copy v-else class="w-3 h-3" />
                    一键复制
                  </button>
                </div>
                <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);">export ANTHROPIC_BASE_URL={{ baseUrl }}
export ANTHROPIC_AUTH_TOKEN={{ effectiveApiKey }}</pre>
              </div>

              <!-- 方式 B：settings.json -->
              <div class="space-y-2 mt-3">
                <div class="flex items-center justify-between">
                  <p class="text-xs text-white/25 uppercase tracking-widest font-medium">方式 B：~/.claude/settings.json（项目无关的全局配置）</p>
                  <button @click="copy('cc_json', JSON.stringify({env:{ANTHROPIC_BASE_URL:baseUrl,ANTHROPIC_AUTH_TOKEN:effectiveApiKey}}, null, 2))"
                    class="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg transition-all flex-shrink-0 ml-2"
                    :style="copied['cc_json'] ? 'background:rgba(0,229,160,0.12);border:1px solid rgba(0,229,160,0.25);color:#00e5a0;' : 'background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);color:rgba(255,255,255,0.35);'">
                    <CheckCircle2 v-if="copied['cc_json']" class="w-3 h-3" />
                    <Copy v-else class="w-3 h-3" />
                    一键复制
                  </button>
                </div>
                <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);">{
  "env": {
    "ANTHROPIC_BASE_URL": "{{ baseUrl }}",
    "ANTHROPIC_AUTH_TOKEN": "{{ effectiveApiKey }}"
  }
}</pre>
              </div>
            </div>

            <!-- 第三步：运行 -->
            <div>
              <div class="flex items-center gap-2 mb-3">
                <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold" style="background:rgba(251,146,60,0.2); color:#fb923c;">3</span>
                <p class="text-sm font-semibold text-white/70">进入项目目录，运行 claude</p>
              </div>
              <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);">cd your-project
claude</pre>
            </div>

            <div class="rounded-xl p-3 sm:p-4 flex gap-3" style="background:rgba(0,229,160,0.04); border:1px solid rgba(0,229,160,0.12);">
              <span class="text-sm flex-shrink-0">💡</span>
              <p class="text-xs text-white/40 leading-relaxed min-w-0">
                首次运行会提示登录，由于已配置自定义代理，直接跳过即可（选择 Skip）。本代理支持
                <code class="font-mono text-white/60">claude-sonnet-4.6</code>、<code class="font-mono text-white/60">claude-opus-4.6</code> 等全系列模型，也可通过
                <code class="font-mono" style="color:#00e5a0;">claude --model claude-sonnet-4.6</code> 显式指定模型。
              </p>
            </div>

          </div>
        </div>


        <!-- ── OpenCode ─────────────────────────────────────────────────────── -->
        <div id="sec-opencode" class="rounded-2xl overflow-hidden" style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
          <div class="px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-3 sm:gap-4" style="border-bottom:1px solid rgba(255,255,255,0.05);">
            <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(34,197,94,0.1); border:1px solid rgba(34,197,94,0.2);">
              <span class="text-base">🟢</span>
            </div>
            <div class="min-w-0">
              <p class="font-semibold text-white/85 text-sm sm:text-base">OpenCode</p>
              <p class="text-xs text-white/30 mt-0.5">开源终端 AI 编程助手，基于 Node.js，支持 macOS / Linux / Windows</p>
            </div>
            <div class="ml-auto flex items-center gap-2 flex-shrink-0">
              <a href="https://opencode.ai/docs" target="_blank"
                class="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full font-semibold hover:opacity-80 transition-opacity"
                style="color:#22c55e; background:rgba(34,197,94,0.1); border:1px solid rgba(34,197,94,0.2);">
                文档 ↗
              </a>
              <a href="https://github.com/sst/opencode" target="_blank"
                class="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full font-semibold hover:opacity-80 transition-opacity"
                style="color:#00d4ff; background:rgba(0,212,255,0.08); border:1px solid rgba(0,212,255,0.2);">
                GitHub ↗
              </a>
            </div>
          </div>
          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-5">
            <p class="text-sm text-white/50 leading-relaxed">OpenCode 是完全开源的终端 AI 助手，支持多 provider、MCP 服务器及 TUI 界面。通过自定义 provider 接入本代理，可在终端中使用全部模型。</p>

            <!-- 一键安装脚本 -->
            <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(34,197,94,0.2); background:rgba(34,197,94,0.03);">
              <div class="flex items-center gap-2 px-4 py-3">
                <span class="text-sm">🚀</span>
                <span class="text-sm font-semibold flex-1 min-w-0" style="color:#22c55e;">一键安装脚本（macOS / Linux）</span>
                <!-- 复制脚本地址 -->
                <button v-if="quickKey" @click="copyInstallUrl('opencode')" :disabled="installUrlLoading['install_url_opencode']"
                  class="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg transition-all font-semibold flex-shrink-0 disabled:opacity-50"
                  :style="copied['install_url_opencode'] ? 'background:rgba(0,229,160,0.15);border:1px solid rgba(0,229,160,0.3);color:#00e5a0;' : 'background:rgba(34,197,94,0.12);border:1px solid rgba(34,197,94,0.25);color:#22c55e;'">
                  <RefreshCw v-if="installUrlLoading['install_url_opencode']" class="w-3 h-3 animate-spin" />
                  <CheckCircle2 v-else-if="copied['install_url_opencode']" class="w-3 h-3" />
                  <Link v-else class="w-3 h-3" />
                  {{ copied['install_url_opencode'] ? '已复制' : '复制脚本地址' }}
                </button>
                <span v-else class="text-xs text-white/20 flex-shrink-0">生成 Key 后可用</span>
                <!-- 展开/折叠 -->
                <button @click="showScript['oc']=!showScript['oc']" class="p-1 rounded-lg hover:bg-white/5 flex-shrink-0 transition-colors">
                  <component :is="showScript['oc'] ? ChevronDown : ChevronRight" class="w-4 h-4" style="color:rgba(34,197,94,0.6);" />
                </button>
              </div>
              <div v-if="showScript['oc']" class="px-4 pb-4 space-y-3">
                <p class="text-xs text-white/35">复制下方脚本，粘贴到终端执行，自动安装 OpenCode 并写入配置。</p>
                <div class="relative">
                  <pre class="text-xs font-mono rounded-xl p-4 overflow-x-auto leading-relaxed w-full max-h-72" style="background:rgba(0,0,0,0.5); color:#8ba3c7; border:1px solid rgba(255,255,255,0.06);">{{ openCodeInstallScript }}</pre>
                  <button @click="copy('oc_script', openCodeInstallScript)"
                    class="absolute top-3 right-3 flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg transition-all font-semibold"
                    :style="copied['oc_script'] ? 'background:rgba(0,229,160,0.2);border:1px solid rgba(0,229,160,0.4);color:#00e5a0;' : 'background:rgba(255,255,255,0.07);border:1px solid rgba(255,255,255,0.12);color:rgba(255,255,255,0.5);'">
                    <CheckCircle2 v-if="copied['oc_script']" class="w-3 h-3" />
                    <Copy v-else class="w-3 h-3" />
                    {{ copied['oc_script'] ? '已复制' : '复制脚本' }}
                  </button>
                </div>
                <p class="text-[11px] text-white/20">⚠ 脚本中含有你的 API Key，请勿分享给他人。</p>
              </div>
            </div>

            <!-- 安装 -->
            <div>
              <div class="flex items-center gap-2 mb-3">
                <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold" style="background:rgba(34,197,94,0.2); color:#22c55e;">1</span>
                <p class="text-sm font-semibold text-white/70">安装 OpenCode</p>
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div v-for="p in [
                  { label: '全局安装（推荐）', cmd: 'npm install -g opencode-ai' },
                  { label: '无需安装（临时使用）', cmd: 'npx opencode-ai@latest' },
                ]" :key="p.label" class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.07);">
                  <p class="px-3 py-2 text-[10px] text-white/30 font-medium tracking-wide" style="background:rgba(0,0,0,0.3); border-bottom:1px solid rgba(255,255,255,0.05);">{{ p.label }}</p>
                  <div class="relative">
                    <pre class="text-xs font-mono p-3 overflow-x-auto w-full" style="color:#8ba3c7;">{{ p.cmd }}</pre>
                    <button @click="copy('oc_install_'+p.label, p.cmd)"
                      class="absolute top-2 right-2 p-1.5 rounded-lg transition-all"
                      style="background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.08);">
                      <CheckCircle2 v-if="copied['oc_install_'+p.label]" class="w-3 h-3" style="color:#00e5a0;" />
                      <Copy v-else class="w-3 h-3 text-white/30" />
                    </button>
                  </div>
                </div>
              </div>
              <p class="text-xs text-white/25 mt-2">需要 Node.js 18+。macOS 用户可通过 <code class="font-mono" style="color:rgba(255,255,255,0.45);">brew install node</code> 安装。</p>
            </div>

            <!-- 配置 -->
            <div>
              <div class="flex items-center gap-2 mb-3">
                <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold" style="background:rgba(34,197,94,0.2); color:#22c55e;">2</span>
                <p class="text-sm font-semibold text-white/70">写入配置文件 <code class="font-mono text-xs font-normal text-white/35 ml-1">~/.config/opencode/config.json</code></p>
              </div>
              <div class="space-y-2">
                <div class="flex items-center justify-between">
                  <p class="text-xs text-white/25 uppercase tracking-widest font-medium">config.json</p>
                   <button @click="copy('oc_config', openCodeConfig)"
                    class="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg transition-all flex-shrink-0 ml-2"
                    :style="copied['oc_config'] ? 'background:rgba(0,229,160,0.12);border:1px solid rgba(0,229,160,0.25);color:#00e5a0;' : 'background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);color:rgba(255,255,255,0.35);'">
                    <CheckCircle2 v-if="copied['oc_config']" class="w-3 h-3" />
                    <Copy v-else class="w-3 h-3" />
                    一键复制
                  </button>
                </div>
                <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);">{{ openCodeConfig }}</pre>
              </div>
            </div>

            <!-- 运行 -->
            <div>
              <div class="flex items-center gap-2 mb-3">
                <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold" style="background:rgba(34,197,94,0.2); color:#22c55e;">3</span>
                <p class="text-sm font-semibold text-white/70">运行</p>
              </div>
              <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);">opencode           # 启动 TUI 界面
opencode chat "帮我写一个快速排序"   # 直接提问</pre>
            </div>



        <!-- ── Cherry Studio ────────────────────────────────────────────────── -->
        <div id="sec-cherry" class="rounded-2xl overflow-hidden" style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
          <div class="px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-3 sm:gap-4" style="border-bottom:1px solid rgba(255,255,255,0.05);">
            <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(239,68,68,0.1); border:1px solid rgba(239,68,68,0.2);">
              <span class="text-base">🍒</span>
            </div>
            <div class="min-w-0">
              <p class="font-semibold text-white/85 text-sm sm:text-base">Cherry Studio</p>
              <p class="text-xs text-white/30 mt-0.5">多模型 AI 桌面客户端，支持 Windows / macOS / Linux，免费开源</p>
            </div>
            <div class="ml-auto flex items-center gap-2 flex-shrink-0">
              <a href="https://github.com/CherryHQ/cherry-studio/releases/latest" target="_blank"
                class="flex items-center gap-1 text-xs px-2.5 py-1 rounded-full font-semibold hover:opacity-80 transition-opacity"
                style="color:#ef4444; background:rgba(239,68,68,0.1); border:1px solid rgba(239,68,68,0.2);">
                下载 ↗
              </a>
              <span class="text-xs px-2.5 py-1 rounded-full font-semibold" style="color:#00d4ff; background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2);">OpenAI 兼容</span>
            </div>
          </div>
          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-4">

            <!-- 第一步：下载 -->
            <div class="flex items-start gap-3">
              <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5" style="background:rgba(239,68,68,0.15); color:#ef4444;">1</span>
              <div class="min-w-0">
                <p class="text-sm text-white/65">前往 GitHub 下载安装包并安装</p>
                <a href="https://github.com/CherryHQ/cherry-studio/releases/latest" target="_blank"
                  class="inline-flex items-center gap-1.5 mt-1.5 text-xs px-3 py-1.5 rounded-lg font-semibold hover:opacity-80 transition-opacity"
                  style="color:#ef4444; background:rgba(239,68,68,0.08); border:1px solid rgba(239,68,68,0.2);">
                  github.com/CherryHQ/cherry-studio ↗
                </a>
                <p class="text-xs text-white/25 mt-1">Windows 下载 <code class="font-mono">.exe</code>；macOS 下载 <code class="font-mono">.dmg</code>；Linux 下载 <code class="font-mono">.AppImage</code> 或 <code class="font-mono">.deb</code></p>
              </div>
            </div>

            <!-- 第二步：添加服务商 -->
            <div class="flex items-start gap-3">
              <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5" style="background:rgba(239,68,68,0.15); color:#ef4444;">2</span>
              <div class="min-w-0 w-full">
                <p class="text-sm text-white/65 mb-2">打开 Cherry Studio → 左下角「⚙️ 设置」→「模型服务」→ 点击「添加」，类型选 <strong class="text-white/80">OpenAI</strong></p>
                <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.07);">
                  <div class="grid px-4 py-2 text-[10px] font-semibold text-white/25 uppercase tracking-widest" style="grid-template-columns:1fr 2fr 28px; background:rgba(0,0,0,0.35); border-bottom:1px solid rgba(255,255,255,0.05);">
                    <span>字段</span><span>填写内容</span><span></span>
                  </div>
                  <div v-for="row in [
                    { field: 'API 地址（Base URL）', value: `${baseUrl}/v1`, color: '#00e5a0', copyKey: 'cs_url2', copyVal: `${baseUrl}/v1` },
                    { field: 'API Key', value: displayApiKey, color: '#00d4ff', copyKey: 'cs_key2', copyVal: effectiveApiKey },
                    { field: '名称（自定义）', value: '实验室代理', color: '#a78bfa', copyKey: '', copyVal: '' },
                  ]" :key="row.field"
                    class="grid px-4 py-2.5 text-xs items-center gap-2"
                    style="grid-template-columns:1fr 2fr 28px; border-bottom:1px solid rgba(255,255,255,0.04);">
                    <span class="text-white/40">{{ row.field }}</span>
                    <code class="font-mono break-all min-w-0" :style="`color:${row.color}`">{{ row.value }}</code>
                    <button v-if="row.copyKey" @click="copy(row.copyKey, row.copyVal)"
                      class="text-white/20 hover:text-white/60 transition-colors flex-shrink-0">
                      <CheckCircle2 v-if="copied[row.copyKey]" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                      <Copy v-else class="w-3.5 h-3.5" />
                    </button>
                    <span v-else></span>
                  </div>
                </div>
              </div>
            </div>

            <!-- 第三步：验证 -->
            <div class="flex items-start gap-3">
              <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5" style="background:rgba(239,68,68,0.15); color:#ef4444;">3</span>
              <p class="text-sm text-white/65">点击「检查」或「连通性测试」，显示绿色 ✓ 即成功。回到主界面，从模型下拉列表选择模型开始对话。</p>
            </div>

            <!-- 第四步：添加模型 -->
            <div class="flex items-start gap-3">
              <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5" style="background:rgba(239,68,68,0.15); color:#ef4444;">4</span>
              <div class="min-w-0">
                <p class="text-sm text-white/65">在服务商设置页点击「添加模型」，或直接在对话界面的模型选择器中手动输入模型名。</p>
                <p class="text-xs text-white/30 mt-1">常用模型：<code class="font-mono" style="color:#a78bfa;">gpt-4o</code>、<code class="font-mono" style="color:#a78bfa;">claude-sonnet-4.6</code>、<code class="font-mono" style="color:#a78bfa;">claude-opus-4.6</code>。完整列表见上方「可用模型」。</p>
              </div>
            </div>

          </div>
        </div>

        <!-- cc switch -->
        <div id="sec-ccswitch" class="rounded-2xl overflow-hidden" style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
          <div class="px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-3 sm:gap-4" style="border-bottom:1px solid rgba(255,255,255,0.05);">
            <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(167,139,250,0.1); border:1px solid rgba(167,139,250,0.2);">
              <span class="text-base">🔀</span>
            </div>
            <div class="min-w-0">
              <p class="font-semibold text-white/85 text-sm sm:text-base">CC-Switch</p>
              <p class="text-xs text-white/30 mt-0.5">Claude Code / Codex / Gemini CLI 供应商可视化切换工具（GUI + CLI）</p>
            </div>
            <span class="ml-auto text-xs px-2.5 py-1 rounded-full font-semibold flex-shrink-0" style="color:#a78bfa; background:rgba(167,139,250,0.1); border:1px solid rgba(167,139,250,0.2);">Tauri / Rust</span>
          </div>
          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-5">
            <p class="text-sm text-white/50 leading-relaxed">CC-Switch 是一个跨平台 GUI 工具，支持对 Claude Code、Codex、Gemini CLI 的 API 供应商、MCP 服务器、Skills 和系统提示词进行可视化管理。以下是接入本实验室代理的配置步骤。</p>

            <!-- 安装 -->
            <div>
              <p class="text-xs text-white/25 uppercase tracking-widest font-medium mb-3">安装 CC-Switch（选择你的平台）</p>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div v-for="p in [
                  { label: 'macOS (Homebrew)', code: 'brew tap farion1231/ccswitch\nbrew install --cask cc-switch' },
                  { label: 'Linux (Debian/Ubuntu)', code: 'wget https://github.com/farion1231/cc-switch/releases/latest/download/cc-switch_x.x.x_amd64.deb\nsudo dpkg -i cc-switch_*.deb' },
                  { label: 'Windows', code: '# 前往 GitHub Releases 下载 .msi 安装包\nhttps://github.com/farion1231/cc-switch/releases/latest' },
                ]" :key="p.label" class="rounded-xl overflow-hidden min-w-0" style="border:1px solid rgba(255,255,255,0.06);">
                  <p class="px-3 py-2 text-xs text-white/30 font-medium" style="background:rgba(0,0,0,0.3); border-bottom:1px solid rgba(255,255,255,0.05);">{{ p.label }}</p>
                  <pre class="text-xs font-mono p-3 overflow-x-auto w-full" style="color:#8ba3c7;">{{ p.code }}</pre>
                </div>
              </div>
            </div>

            <!-- 配置步骤 -->
            <div>
              <p class="text-xs text-white/25 uppercase tracking-widest font-medium mb-3">配置 Claude Code 接入实验室代理</p>
              <ol class="space-y-3">
                <li v-for="(step, i) in [
                  { title: '打开 CC-Switch，在顶部分组条选择「Claude」标签', tip: '' },
                  { title: '在供应商列表中点击「添加」，选择「自定义」类型', tip: '' },
                  { title: '填写供应商信息', tip: '名称随意，API 地址填本服务地址，API Key 填你的接入 Key' },
                  { title: '点击「添加」保存，然后在主界面点击该供应商右侧的「启用」，显示「使用中」即完成', tip: '' },
                  { title: '进入设置 → 通用，勾选「跳过 Claude Code 初次安装确认」', tip: '避免每次启动时弹出安装向导' },
                  { title: '终端运行 claude，出现对话界面并能正常回复即成功', tip: '' },
                ]" :key="i" class="flex items-start gap-3">
                  <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5" style="background:rgba(167,139,250,0.15); color:#a78bfa;">{{ i+1 }}</span>
                  <div class="min-w-0">
                    <p class="text-sm text-white/65">{{ step.title }}</p>
                    <p v-if="step.tip" class="text-xs text-white/30 mt-0.5">{{ step.tip }}</p>
                  </div>
                </li>
              </ol>
            </div>

            <!-- 填写字段表 -->
            <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.06);">
              <div class="grid grid-cols-2 px-4 py-2.5 text-xs font-semibold text-white/25 uppercase tracking-widest" style="background:rgba(0,0,0,0.3); border-bottom:1px solid rgba(255,255,255,0.05);">
                <span>配置字段</span><span>填写内容</span>
              </div>
              <div v-for="row in [
                { field: 'API 地址 / Base URL', value: `${baseUrl}`, color: '#00e5a0', key: 'ccs_url' },
                { field: 'API Key', value: displayApiKey, color: '#00d4ff', key: 'ccs_key' },
                { field: '名称', value: '实验室代理（自定义）', color: '#a78bfa', key: '' },
              ]" :key="row.field"
                class="grid grid-cols-2 px-4 py-3 text-xs items-center gap-2"
                style="border-bottom:1px solid rgba(255,255,255,0.04);">
                <span class="text-white/40 font-medium">{{ row.field }}</span>
                <div class="flex items-center gap-2 min-w-0">
                  <code class="font-mono break-all min-w-0 flex-1" :style="`color:${row.color}`">{{ row.value }}</code>
                  <button v-if="row.key==='ccs_url'" @click="copyCcsUrl()"
                    class="text-white/20 hover:text-white/60 transition-colors flex-shrink-0">
                    <CheckCircle2 v-if="copied['ccs_url']" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                    <Copy v-else class="w-3.5 h-3.5" />
                  </button>
                  <button v-else-if="row.key==='ccs_key'" @click="copy('ccs_key', effectiveApiKey)"
                    class="text-white/20 hover:text-white/60 transition-colors flex-shrink-0">
                    <CheckCircle2 v-if="copied['ccs_key']" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                    <Copy v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>

            <!-- CLI 模式 -->
            <div class="space-y-2">
              <p class="text-xs text-white/25 uppercase tracking-widest font-medium">CC-Switch CLI（服务器 / 无 GUI 环境）</p>
              <div class="relative w-full min-w-0">
                <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);"># macOS / Linux 安装 cc-switch-cli
curl -LO https://github.com/saladday/cc-switch-cli/releases/latest/download/cc-switch-cli-darwin-universal.tar.gz
tar -xzf cc-switch-cli-darwin-universal.tar.gz && chmod +x cc-switch && sudo mv cc-switch /usr/local/bin/

# 添加供应商
cc-switch provider add

# 切换供应商
cc-switch provider list
cc-switch provider switch &lt;id&gt;</pre>
              </div>
            </div>

            <div class="rounded-xl p-3 sm:p-4 flex gap-3" style="background:rgba(167,139,250,0.04); border:1px solid rgba(167,139,250,0.12);">
              <span class="text-sm flex-shrink-0">🔗</span>
              <p class="text-xs text-white/40 leading-relaxed min-w-0">
                GUI 版本：<a href="https://github.com/farion1231/cc-switch/releases/latest" target="_blank" style="color:#a78bfa;" class="hover:opacity-70 transition-opacity">github.com/farion1231/cc-switch</a> &nbsp;|&nbsp;
                CLI 版本：<a href="https://github.com/saladday/cc-switch-cli/releases/latest" target="_blank" style="color:#a78bfa;" class="hover:opacity-70 transition-opacity">github.com/saladday/cc-switch-cli</a>
              </p>
            </div>
          </div>
        </div>

        <!-- VS Code Copilot Chat (oai-compatible-copilot) -->
        <div id="sec-vscode" class="rounded-2xl overflow-hidden" style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
          <div class="px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-3 sm:gap-4" style="border-bottom:1px solid rgba(255,255,255,0.05);">
            <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(0,229,160,0.1); border:1px solid rgba(0,229,160,0.25);">
              <span class="text-base">🔌</span>
            </div>
            <div class="min-w-0">
              <p class="font-semibold text-white/85 text-sm sm:text-base">VS Code Copilot Chat（OAI Compatible Provider）</p>
              <p class="text-xs text-white/30 mt-0.5">通过 oai-compatible-copilot 扩展，将本系统接入 VS Code Copilot Chat 与内联补全</p>
            </div>
            <a href="https://github.com/JohnnyZ93/oai-compatible-copilot" target="_blank"
              class="ml-auto flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full font-semibold flex-shrink-0 transition-colors hover:opacity-80"
              style="color:#00e5a0; background:rgba(0,229,160,0.08); border:1px solid rgba(0,229,160,0.2);">
              <span>GitHub</span>
              <svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/></svg>
            </a>
          </div>
          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-5">
            <!-- 安装步骤 -->
            <div>
              <p class="text-xs text-white/25 uppercase tracking-widest font-medium mb-3">安装与配置</p>
              <ol class="space-y-3">
                <li v-for="(step, i) in [
                  { title: '在 VS Code 扩展市场搜索「oai-compatible-copilot」并安装', tip: '或访问 github.com/JohnnyZ93/oai-compatible-copilot 查看最新安装方式' },
                  { title: '打开 VS Code 用户设置 JSON（Ctrl/Cmd+Shift+P → Open User Settings JSON）', tip: '' },
                  { title: '添加以下配置（替换 apiKey 为你的 API Key）', tip: '' },
                ]" :key="i" class="flex items-start gap-3">
                  <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5" style="background:rgba(0,229,160,0.12); color:#00e5a0;">{{ i+1 }}</span>
                  <div class="min-w-0">
                    <p class="text-sm text-white/65">{{ step.title }}</p>
                    <p v-if="step.tip" class="text-xs text-white/30 mt-0.5">{{ step.tip }}</p>
                  </div>
                </li>
              </ol>
            </div>

            <!-- settings.json 示例 -->
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <p class="text-xs text-white/25 uppercase tracking-widest font-medium">settings.json 配置示例</p>
                <button @click="copyOaiCopilotJson()"
                  class="flex items-center gap-1.5 text-xs text-white/25 hover:text-white/60 transition-colors px-2 py-1 rounded-lg"
                  style="border:1px solid rgba(255,255,255,0.07);">
                  <CheckCircle2 v-if="copied['oai_copilot_json']" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                  <Copy v-else class="w-3.5 h-3.5" />复制
                </button>
              </div>
              <pre class="text-xs sm:text-sm font-mono rounded-xl p-3 sm:p-4 overflow-x-auto leading-relaxed w-full" style="background:rgba(0,0,0,0.4); color:#8ba3c7; border:1px solid rgba(255,255,255,0.05);">"oaicopilot.baseUrl": "{{ baseUrl }}/v1",
"oaicopilot.apiKey": "{{ effectiveApiKey }}",
"oaicopilot.models": [
  {
    "id": "claude-sonnet-4.6",
    "owned_by": "Anthropic",
    "displayName": "Claude Sonnet 4.6",
    "context_length": 128000,
    "max_tokens": 32000,
    "vision": true,
    "family": "Claude Sonnet",
    "apiMode": "openai"
  },
  {
    "id": "gpt-4o",
    "owned_by": "OpenAI",
    "displayName": "GPT-4o",
    "context_length": 128000,
    "max_tokens": 16384,
    "vision": true,
    "family": "GPT-4o",
    "apiMode": "openai"
  }
]</pre>
              <p class="text-xs text-white/30 leading-relaxed">
                <code class="font-mono" style="color:#00e5a0;">oaicopilot.models</code> 中每个条目对应一个可切换的模型。
                <code class="font-mono" style="color:#a78bfa;">apiMode</code> 通常填 <code class="font-mono" style="color:#fbbf24;">openai</code>；
                若模型仅支持 Anthropic 协议（如 Claude 通过 <code class="font-mono">/anthropic</code> 端点），填 <code class="font-mono" style="color:#fbbf24;">anthropic</code>。
              </p>
            </div>

            <!-- 可用模型快捷复制 -->
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <p class="text-xs text-white/25 uppercase tracking-widest font-medium">可用模型（点击复制单条 JSON）</p>
                <button @click="showModelTable = !showModelTable"
                  class="text-xs px-2.5 py-1 rounded-lg transition-all flex items-center gap-1"
                  :style="showModelTable
                    ? 'background:rgba(0,212,255,0.1);color:#00d4ff;border:1px solid rgba(0,212,255,0.2);'
                    : 'background:rgba(255,255,255,0.04);color:rgba(255,255,255,0.3);border:1px solid rgba(255,255,255,0.08);'">
                  <span>{{ showModelTable ? '▲' : '▼' }}</span>
                  <span>规格表</span>
                </button>
              </div>
              <p class="text-xs text-white/30">点击任意模型徽标，即可复制该模型的 JSON 配置片段，直接粘贴到 <code class="font-mono" style="color:#a78bfa;">oaicopilot.models</code> 数组中。悬停可查看上下文规格。</p>
              <div v-if="modelsLoading" class="text-xs text-white/25 py-2">加载中…</div>
              <div v-else class="flex flex-wrap gap-2 pt-1">
                <button v-for="m in effectiveChatModels" :key="m"
                  @click="copy('model_' + m, m)"
                  @mouseenter="showModelTooltip($event, m)"
                  @mouseleave="hoveredModel = null"
                  class="group flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-mono font-medium transition-all"
                  :style="copied['model_' + m]
                    ? 'background:rgba(0,229,160,0.12); border:1px solid rgba(0,229,160,0.3); color:#00e5a0;'
                    : `background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.5); border-left:2px solid ${modelVendorColor(m)};`">
                  <CheckCircle2 v-if="copied['model_' + m]" class="w-3 h-3 flex-shrink-0" />
                  <Copy v-else class="w-3 h-3 flex-shrink-0 opacity-50" />
                  {{ m }}
                  <span v-if="modelsInfo[m]?.preview" class="ml-0.5 text-[9px] px-1 py-0.5 rounded font-semibold" style="background:rgba(251,191,36,0.15);color:#fbbf24;border:1px solid rgba(251,191,36,0.2);">β</span>
                  <span @click.stop="copyModelJson(m)"
                    class="opacity-0 group-hover:opacity-100 transition-opacity ml-0.5 text-[9px] px-1 py-0.5 rounded"
                    :style="copied['model_json_' + m]
                      ? 'background:rgba(0,229,160,0.15);color:#00e5a0;'
                      : 'background:rgba(255,255,255,0.06);color:rgba(255,255,255,0.35);'"
                    title="复制 JSON 配置">
                    {{ copied['model_json_' + m] ? '✓' : 'JSON' }}
                  </span>
                </button>
              </div>

              <!-- Model spec table (collapsible) -->
              <div v-if="showModelTable && Object.keys(modelsInfo).length > 0" class="mt-3 rounded-xl overflow-hidden" style="border:1px solid rgba(0,212,255,0.1);">
                <div class="overflow-x-auto">
                  <table class="w-full text-xs">
                    <thead>
                      <tr style="background:rgba(0,0,0,0.4);border-bottom:1px solid rgba(255,255,255,0.06);">
                        <th class="px-3 py-2.5 text-left text-[10px] text-white/25 uppercase tracking-widest font-semibold">模型</th>
                        <th class="px-3 py-2.5 text-left text-[10px] text-white/25 uppercase tracking-widest font-semibold">厂商</th>
                        <th class="px-3 py-2.5 text-right text-[10px] text-white/25 uppercase tracking-widest font-semibold">上下文窗口</th>
                        <th class="px-3 py-2.5 text-right text-[10px] text-white/25 uppercase tracking-widest font-semibold">最大输出</th>
                        <th class="px-3 py-2.5 text-right text-[10px] text-white/25 uppercase tracking-widest font-semibold">最大提示词</th>
                        <th class="px-3 py-2.5 text-center text-[10px] text-white/25 uppercase tracking-widest font-semibold">能力</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="m in Object.values(modelsInfo).filter(m => m.type !== 'embeddings')"
                        :key="m.id"
                        style="border-bottom:1px solid rgba(255,255,255,0.03);"
                        class="hover:bg-white/[0.02] transition-colors">
                        <td class="px-3 py-2">
                          <div>
                            <span class="font-mono text-white/60">{{ m.id }}</span>
                            <span v-if="m.preview" class="ml-1.5 text-[9px] px-1 py-0.5 rounded font-semibold" style="background:rgba(251,191,36,0.12);color:#fbbf24;border:1px solid rgba(251,191,36,0.2);">β</span>
                          </div>
                          <div class="text-[10px] text-white/25 mt-0.5">{{ m.name }}</div>
                        </td>
                        <td class="px-3 py-2">
                          <span class="text-[10px] px-1.5 py-0.5 rounded font-medium"
                            :style="`background:${vendorColor[m.vendor] || '#888'}18;color:${vendorColor[m.vendor] || '#888'};border:1px solid ${vendorColor[m.vendor] || '#888'}30;`">
                            {{ m.vendor || '—' }}
                          </span>
                        </td>
                        <td class="px-3 py-2 text-right font-mono text-white/50">{{ m.context_window ? fmtTokens(m.context_window) : '—' }}</td>
                        <td class="px-3 py-2 text-right font-mono text-white/50">{{ m.max_output_tokens ? fmtTokens(m.max_output_tokens) : '—' }}</td>
                        <td class="px-3 py-2 text-right font-mono text-white/50">{{ m.max_prompt_tokens ? fmtTokens(m.max_prompt_tokens) : '—' }}</td>
                        <td class="px-3 py-2">
                          <div class="flex items-center justify-center gap-1">
                            <span v-if="m.supports_vision" title="视觉" class="text-[11px]">👁</span>
                            <span v-if="m.supports_tools" title="工具调用" class="text-[11px]">🔧</span>
                            <span v-if="m.supports_reasoning" title="推理/思考模式" class="text-[11px]">🧠</span>
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            <!-- Model hover tooltip (teleported to body) -->
            <Teleport to="body">
              <Transition name="fade">
                <div v-if="hoveredModel && modelsInfo[hoveredModel]"
                  :style="tooltipStyle"
                  class="pointer-events-none w-52 rounded-xl p-3 shadow-xl"
                  style="background:#0c1628;border:1px solid rgba(0,212,255,0.15);backdrop-filter:blur(16px);">
                  <div class="flex items-start justify-between gap-2 mb-2">
                    <span class="font-mono text-[11px] text-white/70 leading-tight break-all">{{ hoveredModel }}</span>
                    <span class="flex-shrink-0 text-[10px] px-1.5 py-0.5 rounded font-medium"
                      :style="`background:${vendorColor[modelsInfo[hoveredModel]?.vendor] || '#888'}18;color:${vendorColor[modelsInfo[hoveredModel]?.vendor] || '#888'};border:1px solid ${vendorColor[modelsInfo[hoveredModel]?.vendor] || '#888'}30;`">
                      {{ modelsInfo[hoveredModel]?.vendor || '?' }}
                    </span>
                  </div>
                  <div class="space-y-1.5">
                    <div class="flex justify-between text-[11px]">
                      <span class="text-white/30">上下文窗口</span>
                      <span class="font-mono font-semibold" style="color:#00d4ff;">{{ fmtTokens(modelsInfo[hoveredModel]?.context_window) }}</span>
                    </div>
                    <div class="flex justify-between text-[11px]">
                      <span class="text-white/30">最大输出</span>
                      <span class="font-mono font-semibold" style="color:#00e5a0;">{{ fmtTokens(modelsInfo[hoveredModel]?.max_output_tokens) }}</span>
                    </div>
                    <div class="flex justify-between text-[11px]">
                      <span class="text-white/30">最大提示词</span>
                      <span class="font-mono text-white/40">{{ fmtTokens(modelsInfo[hoveredModel]?.max_prompt_tokens) }}</span>
                    </div>
                  </div>
                  <div v-if="modelsInfo[hoveredModel]?.supports_vision || modelsInfo[hoveredModel]?.supports_tools || modelsInfo[hoveredModel]?.supports_reasoning"
                    class="flex items-center gap-2 mt-2 pt-2" style="border-top:1px solid rgba(255,255,255,0.06);">
                    <span v-if="modelsInfo[hoveredModel]?.supports_vision" class="text-[10px] text-white/40 flex items-center gap-0.5">👁 视觉</span>
                    <span v-if="modelsInfo[hoveredModel]?.supports_tools" class="text-[10px] text-white/40 flex items-center gap-0.5">🔧 工具</span>
                    <span v-if="modelsInfo[hoveredModel]?.supports_reasoning" class="text-[10px] text-white/40 flex items-center gap-0.5">🧠 推理</span>
                  </div>
                </div>
              </Transition>
            </Teleport>

            <!-- 字段说明表 -->
            <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.06);">
              <div class="grid px-4 py-2.5 text-xs font-semibold text-white/25 uppercase tracking-widest" style="grid-template-columns:1fr 1fr 1.5fr; background:rgba(0,0,0,0.3); border-bottom:1px solid rgba(255,255,255,0.05);">
                <span>字段</span><span>类型</span><span>说明</span>
              </div>
              <div v-for="row in [
                { field: 'id', type: 'string', desc: '模型 ID，需与本系统 /v1/models 返回一致' },
                { field: 'displayName', type: 'string', desc: 'VS Code 中显示的模型名称' },
                { field: 'apiMode', type: 'openai | anthropic', desc: '协议类型，本系统均可用 openai' },
                { field: 'context_length', type: 'number', desc: '上下文窗口大小（tokens）' },
                { field: 'max_tokens', type: 'number', desc: '单次最大输出 tokens' },
                { field: 'vision', type: 'boolean', desc: '是否支持图片输入' },
                { field: 'reasoning.enabled', type: 'boolean', desc: '是否启用推理模式（o 系列/思考模型）' },
              ]" :key="row.field"
                class="grid px-4 py-2.5 text-xs items-start gap-2"
                style="grid-template-columns:1fr 1fr 1.5fr; border-bottom:1px solid rgba(255,255,255,0.04);">
                <code class="font-mono" style="color:#00e5a0;">{{ row.field }}</code>
                <code class="font-mono text-white/35">{{ row.type }}</code>
                <span class="text-white/40">{{ row.desc }}</span>
              </div>
            </div>

            <div class="rounded-xl p-3 sm:p-4 flex gap-3" style="background:rgba(0,229,160,0.04); border:1px solid rgba(0,229,160,0.12);">
              <span class="text-sm flex-shrink-0">💡</span>
              <p class="text-xs text-white/40 leading-relaxed min-w-0">此扩展同时接管 <strong class="text-white/60">内联补全（Tab 补全）</strong> 与 <strong class="text-white/60">Copilot Chat</strong>，无需 GitHub Copilot 订阅即可使用。安装后需禁用原生 GitHub Copilot 扩展以避免冲突。</p>
            </div>
          </div>
        </div>
            <div class="rounded-xl p-3 sm:p-4 flex gap-3" style="background:rgba(34,197,94,0.04); border:1px solid rgba(34,197,94,0.12);">
              <span class="text-sm flex-shrink-0">💡</span>
              <p class="text-xs text-white/40 leading-relaxed min-w-0">
                在 TUI 界面内可使用 <code class="font-mono" style="color:#22c55e;">/model</code> 命令切换模型，输入
                <code class="font-mono" style="color:#22c55e;">lab-copilot/</code> 前缀后跟模型名，例如
                <code class="font-mono" style="color:#22c55e;">lab-copilot/gpt-4o</code>。
                配置多 provider 或 MCP 服务器请参考
                <a href="https://opencode.ai/docs" target="_blank" style="color:#22c55e;" class="hover:opacity-70 transition-opacity">opencode.ai/docs</a>。
              </p>
            </div>
          </div>
        </div>

        <!-- OpenCode / Cursor 等其他客户端 -->
        <div id="sec-other" class="rounded-2xl overflow-hidden" style="background:rgba(15,24,41,0.8); border:1px solid rgba(255,255,255,0.06);">
          <div class="px-4 sm:px-6 py-4 sm:py-5 flex items-center gap-3 sm:gap-4" style="border-bottom:1px solid rgba(255,255,255,0.05);">
            <div class="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2);">
              <span class="text-base">🖥️</span>
            </div>
            <div class="min-w-0">
              <p class="font-semibold text-white/85 text-sm sm:text-base">其他 OpenAI 兼容客户端</p>
              <p class="text-xs text-white/30 mt-0.5">Cursor、Chatbox、Lobechat、Lobechat 等支持自定义 OpenAI Base URL 的客户端</p>
            </div>
            <span class="ml-auto text-xs px-2.5 py-1 rounded-full font-semibold flex-shrink-0" style="color:#00d4ff; background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2);">OpenAI 兼容</span>
          </div>
          <div class="px-4 sm:px-6 py-4 sm:py-5 space-y-4">
            <p class="text-sm text-white/50 leading-relaxed">凡是支持自定义 OpenAI Base URL 的客户端均可接入，通用配置如下：</p>
            <div class="rounded-xl overflow-hidden" style="border:1px solid rgba(255,255,255,0.06);">
              <div class="grid grid-cols-2 px-4 py-2.5 text-xs font-semibold text-white/25 uppercase tracking-widest" style="background:rgba(0,0,0,0.3); border-bottom:1px solid rgba(255,255,255,0.05);">
                <span>配置项</span><span>填写值</span>
              </div>
              <div v-for="row in [
                { field: 'Base URL / API 地址', value: `${baseUrl}/v1`, color: '#00e5a0', key: 'other_url', copyVal: `${baseUrl}/v1` },
                { field: 'API Key', value: displayApiKey, color: '#00d4ff', key: 'other_key', copyVal: effectiveApiKey },
                { field: '模型名', value: '任意，如 gpt-4o / claude-sonnet-4.6', color: '#a78bfa', key: '', copyVal: '' },
              ]" :key="row.field"
                class="grid grid-cols-2 px-4 py-3 text-xs items-center gap-2"
                style="border-bottom:1px solid rgba(255,255,255,0.04);">
                <span class="text-white/40 font-medium">{{ row.field }}</span>
                <div class="flex items-center gap-2 min-w-0">
                  <code class="font-mono break-all min-w-0 flex-1" :style="`color:${row.color}`">{{ row.value }}</code>
                  <button v-if="row.key" @click="copy(row.key, row.copyVal)"
                    class="text-white/20 hover:text-white/60 transition-colors flex-shrink-0">
                    <CheckCircle2 v-if="copied[row.key]" class="w-3.5 h-3.5" style="color:#00e5a0;" />
                    <Copy v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
            <div class="rounded-xl p-3 sm:p-4 flex gap-3" style="background:rgba(251,191,36,0.04); border:1px solid rgba(251,191,36,0.12);">
              <span class="text-sm flex-shrink-0">⚠️</span>
              <p class="text-xs text-white/40 leading-relaxed min-w-0">部分客户端会做模型名校验，若模型不可选，请手动输入模型名（如 <code class="font-mono" style="color:#fbbf24;">gpt-4o</code>）或在客户端设置中关闭「只显示已验证模型」选项。</p>
            </div>
          </div>
        </div>

        </div>

        <!-- ════════ TAB: API 参考 ════════ -->
        <div v-else-if="activeDocTab === 'apiref'" class="space-y-4 pb-8">
        <div v-for="g in refGroups" :key="g.id" :id="'sec-ref-'+g.id" class="rounded-2xl overflow-hidden"
          style="background:rgba(10,18,34,0.9); border:1px solid rgba(255,255,255,0.06);">

          <button class="w-full px-5 py-4 flex items-center gap-3 text-left transition-colors"
            :style="refOpen[g.id] ? 'border-bottom:1px solid rgba(255,255,255,0.05);' : 'border-bottom:1px solid transparent;'"
            @click="refOpen[g.id]=!refOpen[g.id]"
            @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.02)'"
            @mouseout="$event.currentTarget.style.background=''">
            <component :is="g.icon" class="w-4 h-4 flex-shrink-0" :style="`color:${g.color}`" />
            <span class="font-semibold text-sm text-white/75">{{ g.label }}</span>
            <span class="text-xs px-2 py-0.5 rounded-md font-semibold ml-1" :style="g.badgeStyle">{{ g.badge }}</span>
            <span class="text-xs text-white/25 ml-2 hidden sm:inline">{{ g.desc }}</span>
            <component :is="refOpen[g.id] ? ChevronDown : ChevronRight" class="w-4 h-4 text-white/20 ml-auto flex-shrink-0" />
          </button>

          <div v-show="refOpen[g.id]" class="divide-y" style="divide-color:rgba(255,255,255,0.04);">
            <div v-for="r in g.routes" :key="r.path"
              class="px-5 py-3.5 grid gap-x-4 gap-y-1.5 items-start"
              style="grid-template-columns: 68px 1fr;">
              <span class="inline-flex items-center justify-center text-xs font-bold rounded-md py-1 px-0 font-mono mt-0.5"
                :style="`background:${methodColor[r.method]?.bg}; border:1px solid ${methodColor[r.method]?.border}; color:${methodColor[r.method]?.text};`">
                {{ r.method }}
              </span>
              <div class="space-y-1">
                <div class="flex items-center gap-2 flex-wrap">
                  <code class="text-sm font-mono text-white/80 break-all">{{ r.path }}</code>
                  <span v-if="r.badge2" class="text-xs px-2 py-0.5 rounded font-semibold"
                    style="color:#00d4ff; background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2);">{{ r.badge2 }}</span>
                </div>
                <p class="text-xs text-white/35 leading-relaxed">{{ r.desc }}</p>
                <div v-if="r.params || r.body || r.resp" class="flex flex-wrap gap-x-4 gap-y-1 pt-0.5">
                  <span v-if="r.params" class="text-xs text-white/25">
                    <span class="text-white/15">Query: </span>
                    <code class="font-mono" style="color:rgba(251,191,36,0.7);">{{ r.params }}</code>
                  </span>
                  <span v-if="r.body" class="text-xs text-white/25">
                    <span class="text-white/15">Body: </span>
                    <code class="font-mono" style="color:rgba(0,212,255,0.6);">{{ r.body }}</code>
                  </span>
                  <span v-if="r.resp" class="text-xs text-white/25">
                    <span class="text-white/15">Response: </span>
                    <code class="font-mono" style="color:rgba(0,229,160,0.6);">{{ r.resp }}</code>
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
        </div>

        <!-- ════════ TAB: 系统架构 ════════ -->
        <div v-else-if="activeDocTab === 'arch'">
        <div class="grid grid-cols-1 2xl:grid-cols-2 gap-4">

        <!-- Request Flow -->
        <div id="sec-arch-flow" class="rounded-2xl p-5 space-y-4" style="background:rgba(10,18,34,0.9); border:1px solid rgba(0,229,160,0.12);">
          <div class="flex items-center gap-2.5">
            <div class="w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(0,229,160,0.1);">
              <Zap class="w-4 h-4" style="color:#00e5a0;" />
            </div>
            <h3 class="font-semibold text-white/80 text-sm">请求链路</h3>
          </div>
          <div class="space-y-2">
            <div v-for="(step, i) in [
              { label: '客户端', desc: '携带 API Key 发起请求' },
              { label: 'API Key 验证', desc: '查询 DB，校验有效期与启用状态' },
              { label: '负载均衡', desc: '选择最优 Copilot 账号（见负载均衡策略）' },
              { label: 'Copilot 代理', desc: '携带 copilot_token 转发至 GitHub Copilot API' },
              { label: '用量记录', desc: '异步写入 usage_records（不阻塞响应）' },
            ]" :key="i" class="flex items-start gap-3">
              <span class="flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold mt-0.5"
                style="background:rgba(0,229,160,0.15); color:#00e5a0;">{{ i+1 }}</span>
              <div>
                <span class="text-xs font-semibold text-white/60">{{ step.label }}</span>
                <span class="text-xs text-white/30 ml-2">{{ step.desc }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Load Balancing -->
        <div id="sec-arch-lb" class="rounded-2xl p-5 space-y-4" style="background:rgba(10,18,34,0.9); border:1px solid rgba(0,212,255,0.12);">
          <div class="flex items-center gap-2.5">
            <div class="w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(0,212,255,0.1);">
              <GitBranch class="w-4 h-4" style="color:#00d4ff;" />
            </div>
            <h3 class="font-semibold text-white/80 text-sm">负载均衡策略</h3>
          </div>
          <div class="space-y-3">
            <div class="rounded-xl p-3.5 space-y-1" style="background:rgba(0,212,255,0.04); border:1px solid rgba(0,212,255,0.1);">
              <p class="text-xs font-semibold" style="color:#00d4ff;">① Session Affinity（优先）</p>
              <p class="text-xs text-white/35 leading-relaxed">同一 API Key 在 <strong class="text-white/50">5 分钟</strong>内的请求优先路由到上次使用的账号，提升多轮对话连贯性。若该账号额度已耗尽则跳过亲和，重新加权选择。TTL 可通过 <code class="font-mono" style="color:#fbbf24;">SESSION_AFFINITY_TTL</code> 环境变量配置。</p>
            </div>
            <div class="rounded-xl p-3.5 space-y-1" style="background:rgba(139,92,246,0.04); border:1px solid rgba(139,92,246,0.1);">
              <p class="text-xs font-semibold" style="color:#a78bfa;">② Quota 感知加权随机（降级）</p>
              <p class="text-xs text-white/35 leading-relaxed">
                亲和性失效后按权重随机选账号：<br>
                <code class="font-mono text-xs" style="color:#fbbf24;">weight = quota_remaining² / (近1h请求数 + 1)</code><br>
                使用平方放大差距：剩余量越少被选概率<strong class="text-white/50">显著</strong>降低（例如 300 vs 30 剩余：差距 100×）。额度为 0 时权重 = 0，不参与选择。无限额度账号使用基础权重 1000。
              </p>
            </div>
          </div>
        </div>

        <!-- Caching Layers -->
        <div id="sec-arch-cache" class="rounded-2xl p-5 space-y-4" style="background:rgba(10,18,34,0.9); border:1px solid rgba(251,146,60,0.12);">
          <div class="flex items-center gap-2.5">
            <div class="w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(251,146,60,0.1);">
              <Layers class="w-4 h-4" style="color:#fb923c;" />
            </div>
            <h3 class="font-semibold text-white/80 text-sm">缓存层</h3>
          </div>
          <div class="space-y-2">
            <div v-for="item in [
              { label: 'Copilot Token', ttl: '25 min', desc: '每账号独立，后台自动续期，到期前 60s 刷新' },
              { label: 'Quota 余量', ttl: '5 min', desc: '后台定时全量刷新，直接写入内存池供负载均衡读取' },
              { label: '模型列表', ttl: '5 min', desc: '后台定时拉取，/hub/models 无需 Token 直接返回缓存' },
              { label: '账号用量', ttl: '60 s', desc: 'Dashboard 接口缓存，并发账号较多时明显减少 GitHub API 调用' },
              { label: '前端模型', ttl: '5 min', desc: 'sessionStorage 缓存，后台静默刷新，不阻塞页面加载' },
            ]" :key="item.label" class="flex items-start justify-between gap-3 py-2 border-b last:border-0" style="border-color:rgba(255,255,255,0.04);">
              <div class="flex-1 min-w-0">
                <span class="text-xs font-semibold text-white/60">{{ item.label }}</span>
                <p class="text-xs text-white/25 mt-0.5 leading-relaxed">{{ item.desc }}</p>
              </div>
              <span class="text-xs font-mono px-2 py-1 rounded-lg flex-shrink-0 mt-0.5" style="background:rgba(251,146,60,0.1); color:#fb923c; border:1px solid rgba(251,146,60,0.2);">{{ item.ttl }}</span>
            </div>
          </div>
        </div>

        <!-- Async & Usage Recording -->
        <div class="rounded-2xl p-5 space-y-4" style="background:rgba(10,18,34,0.9); border:1px solid rgba(167,139,250,0.12);">
          <div class="flex items-center gap-2.5">
            <div class="w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(167,139,250,0.1);">
              <RefreshCw class="w-4 h-4" style="color:#a78bfa;" />
            </div>
            <h3 class="font-semibold text-white/80 text-sm">异步与用量记录</h3>
          </div>
          <div class="space-y-3 text-xs text-white/35 leading-relaxed">
            <p><span class="text-white/50 font-semibold">Fire-and-forget 用量记录：</span>每次 AI 代理请求完成后，立即向客户端返回响应，用量数据异步写入 DB（<code class="font-mono" style="color:#fbbf24;">usage_records</code> + <code class="font-mono" style="color:#fbbf24;">usage_daily</code> / <code class="font-mono" style="color:#fbbf24;">ext_usage_records</code>），不阻塞任何响应延迟。</p>
            <p><span class="text-white/50 font-semibold">后台刷新任务：</span>应用启动后并行运行 4 个后台循环 — Copilot Token 刷新（每账号独立）、模型列表刷新（全局 5 min）、Quota 余量刷新（Copilot 5 min）、第三方供应商配额刷新（5 min）。</p>
            <p><span class="text-white/50 font-semibold">流式响应：</span>所有端点均支持 <code class="font-mono" style="color:#fbbf24;">stream: true</code>，使用 Server-Sent Events 逐 token 透传，完成后异步统计 token 数。</p>
            <p><span class="text-white/50 font-semibold">数据库：</span>SQLite + WAL 模式，外键约束 ON DELETE CASCADE，保证账号/供应商删除时关联用量记录级联清理。</p>
          </div>
        </div>

        <!-- Third-party Providers -->
        <div class="rounded-2xl p-5 space-y-4" style="background:rgba(10,18,34,0.9); border:1px solid rgba(139,92,246,0.15);">
          <div class="flex items-center gap-2.5">
            <div class="w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0" style="background:rgba(139,92,246,0.12);">
              <Globe class="w-4 h-4" style="color:#a78bfa;" />
            </div>
            <h3 class="font-semibold text-white/80 text-sm">第三方供应商</h3>
          </div>
          <div class="space-y-3">
            <div class="rounded-xl p-3.5 space-y-1" style="background:rgba(139,92,246,0.04); border:1px solid rgba(139,92,246,0.1);">
              <p class="text-xs font-semibold" style="color:#a78bfa;">管理员配置供应商</p>
              <p class="text-xs text-white/35 leading-relaxed">管理员可在「管理面板 → 第三方接口」中添加任意 OpenAI Compatible 或 Anthropic 兼容接口，设置 Base URL、API Key、配额查询方式（none / OpenAI Usage API / 自定义 HTTP）。添加后可自动获取或手动添加模型列表。</p>
            </div>
            <div class="rounded-xl p-3.5 space-y-1.5" style="background:rgba(0,212,255,0.04); border:1px solid rgba(0,212,255,0.1);">
              <p class="text-xs font-semibold" style="color:#00d4ff;">模型路由优先级</p>
              <p class="text-xs text-white/35 leading-relaxed">当请求的 <code class="font-mono" style="color:#fbbf24;">model</code> 字段匹配某个第三方模型别名时，优先路由至第三方供应商，<strong class="text-white/50">不</strong>消耗 Copilot 账号配额。若多个供应商提供同一模型，则按 <code class="font-mono" style="color:#fbbf24;">quota²/(recent+1)</code> 加权负载均衡。</p>
            </div>
            <div class="rounded-xl p-3.5 space-y-1" style="background:rgba(251,191,36,0.04); border:1px solid rgba(251,191,36,0.1);">
              <p class="text-xs font-semibold" style="color:#fbbf24;">公共模型 vs 私有模型</p>
              <p class="text-xs text-white/35 leading-relaxed"><strong class="text-white/50">公共模型</strong>（is_public=1）：所有用户持 API Key 即可调用，无需绑定 GitHub Copilot 账号。<br><strong class="text-white/50">私有模型</strong>（is_public=0）：仅贡献了 Copilot 账号的用户可调用。</p>
            </div>
            <div class="rounded-xl p-3.5 space-y-1" style="background:rgba(52,211,153,0.04); border:1px solid rgba(52,211,153,0.1);">
              <p class="text-xs font-semibold" style="color:#34d399;">本地 Token 估算</p>
              <p class="text-xs text-white/35 leading-relaxed">
                当第三方供应商的流式响应未携带 <code class="font-mono" style="color:#fbbf24;">usage</code> 字段时，系统在后台异步计算本地估算值：<br>
                • Prompt tokens：请求发出前统计 <code class="font-mono" style="color:#fbbf24;">messages</code> 中所有文本的 UTF-8 字节数 ÷ 3<br>
                • Completion tokens：流式传输期间累积 <code class="font-mono" style="color:#fbbf24;">delta.content</code>，流结束后按同样公式计算<br>
                此估算不阻塞流式输出，也不影响响应延迟。如供应商返回了准确 usage，以供应商数据为准。
              </p>
            </div>
            <div class="space-y-1">
              <p class="text-xs text-white/30 font-semibold">可用端点</p>
              <div class="grid grid-cols-1 gap-1.5 text-xs">
                <div class="flex items-center gap-2 py-1.5 px-3 rounded-lg" style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.05);">
                  <code class="font-mono text-green-400">GET</code>
                  <code class="font-mono text-white/50">/hub/providers</code>
                  <span class="text-white/25 ml-2">列出当前用户可访问的第三方供应商及其模型</span>
                </div>
                <div class="flex items-center gap-2 py-1.5 px-3 rounded-lg" style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.05);">
                  <code class="font-mono text-green-400">GET</code>
                  <code class="font-mono text-white/50">/v1/models</code>
                  <span class="text-white/25 ml-2">返回所有可用模型（含第三方）</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        </div>
        </div>

      </div><!-- /scrollable content -->
    </div><!-- /content area flex row -->

  </div>
</template>
