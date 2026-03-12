<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import * as api from '@/api/index.js'
import { Eye, EyeOff, AlertCircle, Loader2, ArrowRight, FileText, Lock } from 'lucide-vue-next'
import CopilotIcon from '@/components/CopilotIcon.vue'
import CopilotHubLogo from '@/components/CopilotHubLogo.vue'

const router = useRouter()
const auth = useAuthStore()

const mode = ref('login')
const loading = ref(false)
const error = ref('')
const errorKey = ref(0)
const showPwd = ref(false)
const rememberMe = ref(false)
const allowRegistration = ref(true)  // default open until fetched

const form = reactive({ username: '', password: '', display_name: '' })

onMounted(async () => {
  const saved = localStorage.getItem('copilot_hub_remember')
  if (saved) { form.username = saved; rememberMe.value = true }
  // Fetch registration status (no auth needed)
  try {
    const r = await api.getRegistrationStatus()
    allowRegistration.value = r.data.allow_registration
  } catch { /* ignore, default open */ }
})

async function submit() {
  error.value = ''
  if (!form.username.trim()) { error.value = '请输入用户名'; errorKey.value++; return }
  if (!form.password)        { error.value = '请输入密码'; errorKey.value++; return }
  if (mode.value === 'register' && form.password.length < 6) {
    error.value = '密码至少 6 位'; errorKey.value++; return
  }
  loading.value = true
  try {
    const fn = mode.value === 'login' ? api.login : api.register
    const payload = mode.value === 'register'
      ? { username: form.username.trim(), password: form.password, display_name: form.display_name.trim() || form.username.trim() }
      : { username: form.username.trim(), password: form.password }
    const res = await fn(payload)
    // Save / clear remember me
    if (rememberMe.value) localStorage.setItem('copilot_hub_remember', form.username.trim())
    else localStorage.removeItem('copilot_hub_remember')
    await auth.loginWithResponse(res.data)
    router.replace('/dashboard')
  } catch (e) {
    error.value = e?.response?.data?.detail || (mode.value === 'login' ? '用户名或密码错误' : '注册失败，请重试')
    errorKey.value++
  } finally {
    loading.value = false
  }
}

function switchMode() {
  mode.value = mode.value === 'login' ? 'register' : 'login'
  error.value = ''
  form.password = ''
}
</script>

<template>
  <div class="login-page">

    <!-- Background blobs — fixed, never affect layout -->
    <div class="login-bg-layer">
      <div class="glow-blob-top" />
      <div class="glow-blob-bottom" />
      <div class="glow-blob-left" />
      <div class="absolute inset-0 bg-grid opacity-40" />
    </div>

    <!-- Single centered column; z-index above blobs -->
    <div class="w-full max-w-[420px] relative z-10 animate-fade-in">

        <!-- Header — compact on mobile -->
        <div class="text-center mb-4 sm:mb-7">
          <!-- Hub logo: 3 copilots with glow -->
          <div class="inline-block mb-3 sm:mb-4 relative">
            <div class="login-logo-glow" />
            <CopilotHubLogo cls="relative z-10 h-10 sm:h-12" sty="color:#fff;" />
          </div>
          <h1 class="text-2xl sm:text-3xl font-bold text-white tracking-tight">Copilot Hub</h1>
          <p class="text-white/40 text-xs sm:text-sm mt-1 tracking-wide">实验室 AI API 网关</p>
        </div>

        <!-- Card — frosted glass -->
        <div class="login-card rounded-2xl overflow-hidden">

          <!-- Tab -->
          <div class="flex" style="border-bottom:1px solid rgba(255,255,255,0.07);">
            <button v-for="m in [{k:'login',l:'登录'},{k:'register',l:'注册'}]" :key="m.k"
              class="flex-1 py-3 sm:py-4 text-sm font-semibold transition-all duration-200 relative"
              :class="mode === m.k ? 'text-white' : 'text-white/30 hover:text-white/60'"
              :disabled="m.k === 'register' && !allowRegistration"
              @click="m.k === 'register' && !allowRegistration ? null : (mode = m.k, error = '')">
              {{ m.l }}
              <span v-if="mode === m.k" class="tab-indicator absolute bottom-0 left-1/2 -translate-x-1/2 w-10 h-[2px] rounded-full" />
            </button>
          </div>

          <div class="p-5 sm:p-7">
            <!-- Registration closed notice -->
            <div v-if="mode === 'register' && !allowRegistration"
              class="flex items-start gap-3 rounded-xl px-4 py-3.5 mb-4"
              style="background:rgba(251,113,133,0.07);border:1px solid rgba(251,113,133,0.2);">
              <Lock class="w-4 h-4 flex-shrink-0 mt-0.5" style="color:#fb7185;" />
              <div>
                <p class="text-sm font-medium" style="color:#fb7185;">注册已关闭</p>
                <p class="text-xs text-white/40 mt-0.5">管理员已暂停新用户注册，请联系管理员获取账号。</p>
              </div>
            </div>

            <form class="space-y-3.5 sm:space-y-5" @submit.prevent="submit">
              <div v-if="mode === 'register'" class="field-group animate-fade-in">
                <label class="field-label">显示名称（可选）</label>
                <input v-model="form.display_name" type="text" placeholder="你的昵称"
                  class="input-glow w-full px-3.5 py-2.5 sm:px-4 sm:py-3 rounded-xl text-sm" />
              </div>

              <div class="field-group">
                <label class="field-label">用户名</label>
                <input v-model="form.username" type="text" placeholder="username" autocomplete="username"
                  class="input-glow w-full px-3.5 py-2.5 sm:px-4 sm:py-3 rounded-xl text-sm" />
              </div>

              <div class="field-group">
                <label class="field-label">密码</label>
                <div class="relative">
                  <input v-model="form.password" :type="showPwd ? 'text' : 'password'"
                    placeholder="••••••••" autocomplete="current-password"
                    class="input-glow w-full px-3.5 py-2.5 pr-10 sm:px-4 sm:py-3 sm:pr-11 rounded-xl text-sm" />
                  <button type="button"
                    class="absolute right-3 top-1/2 -translate-y-1/2 text-white/25 hover:text-white/70 transition-colors"
                    @click="showPwd = !showPwd">
                    <EyeOff v-if="showPwd" class="w-4 h-4" />
                    <Eye v-else class="w-4 h-4" />
                  </button>
                </div>
                <p v-if="mode === 'register'" class="text-xs text-white/25 mt-1">密码至少 6 位</p>
              </div>

              <!-- Remember me (login only) -->
              <div v-if="mode === 'login'" class="flex items-center gap-2">
                <button type="button" @click="rememberMe = !rememberMe"
                  class="remember-toggle flex-shrink-0 w-4.5 h-4.5 rounded flex items-center justify-center transition-all"
                  :class="rememberMe ? 'remember-on' : 'remember-off'">
                  <svg v-if="rememberMe" class="w-3 h-3" viewBox="0 0 12 12" fill="none">
                    <path d="M2 6l3 3 5-5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
                  </svg>
                </button>
                <span class="text-xs text-white/40 cursor-pointer select-none" @click="rememberMe = !rememberMe">记住用户名</span>
              </div>

              <!-- Error -->
              <div v-if="error" :key="errorKey" class="error-banner error-shake flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl text-xs sm:text-sm font-medium">
                <AlertCircle class="w-3.5 h-3.5 flex-shrink-0" />
                {{ error }}
              </div>

              <!-- Submit button with glow -->
              <div class="btn-glow-wrap">
                <button type="submit" :disabled="loading || (mode === 'register' && !allowRegistration)"
                  class="submit-btn w-full flex items-center justify-center gap-2 py-3 sm:py-3.5 rounded-xl text-sm font-bold transition-all duration-200 disabled:opacity-50 disabled:pointer-events-none relative overflow-hidden group">
                  <span class="btn-shine absolute inset-0 opacity-0 group-hover:opacity-100 transition-opacity duration-300" />
                  <span class="relative flex items-center gap-2">
                    <Loader2 v-if="loading" class="w-4 h-4 animate-spin" />
                    <template v-else>
                      {{ mode === 'login' ? '进入系统' : '创建账号' }}
                      <ArrowRight class="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
                    </template>
                  </span>
                </button>
              </div>
            </form>

            <!-- Switch mode -->
            <p class="text-center text-xs sm:text-sm text-white/30 mt-4 sm:mt-5">
              {{ mode === 'login' ? '还没有账号？' : '已有账号？' }}
              <button class="font-semibold ml-1 transition-colors hover:opacity-80" style="color:#00d4ff;"
                @click="switchMode">
                {{ mode === 'login' ? '立即注册' : '去登录' }}
              </button>
            </p>
          </div>
        </div>

        <!-- API Docs -->
        <div class="mt-3 sm:mt-4">
          <router-link to="/api-docs"
            class="api-docs-btn flex items-center justify-center gap-2 w-full py-2.5 sm:py-3 rounded-xl text-xs sm:text-sm font-medium transition-all">
            <FileText class="w-3.5 h-3.5 sm:w-4 sm:h-4" />
            查看 API 文档
            <span class="opacity-50 ml-0.5">（无需登录）</span>
          </router-link>
        </div>

    </div><!-- /max-w-[420px] -->
  </div><!-- /login-page -->
</template>

<style scoped>
/* ── Page shell ──────────────────────────────────────────────── */
/*
  Simple reliable centering pattern:
  - width: 100% fills the App.vue flex-row parent horizontally
  - min-height: 100dvh guarantees full viewport height
  - display:flex + align/justify center centers content in both axes
  - padding ensures breathing room on small screens
  - When content exceeds viewport (tiny phone + register form):
    the container expands beyond min-height and the document scrolls
*/
.login-page {
  background: #070b14;
  width: 100%;
  min-height: 100vh;
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  box-sizing: border-box;
}

/* Blobs fixed so they never affect layout */
.login-bg-layer {
  position: fixed;
  inset: 0;
  pointer-events: none;
  overflow: hidden;
  z-index: 0;
}

.glow-blob-top {
  position: absolute;
  top: -80px;
  left: 50%;
  transform: translateX(-50%);
  width: 700px;
  height: 400px;
  border-radius: 50%;
  background: radial-gradient(ellipse, rgba(0,212,255,0.18) 0%, transparent 65%);
  filter: blur(40px);
  animation: blob-float 8s ease-in-out infinite;
}
.glow-blob-bottom {
  position: absolute;
  bottom: -100px;
  right: 10%;
  width: 500px;
  height: 350px;
  border-radius: 50%;
  background: radial-gradient(ellipse, rgba(139,92,246,0.12) 0%, transparent 65%);
  filter: blur(60px);
  animation: blob-float 11s ease-in-out infinite reverse;
}
.glow-blob-left {
  position: absolute;
  top: 40%;
  left: -100px;
  width: 300px;
  height: 300px;
  border-radius: 50%;
  background: radial-gradient(ellipse, rgba(0,229,160,0.07) 0%, transparent 65%);
  filter: blur(50px);
  animation: blob-float 13s ease-in-out infinite;
}
@keyframes blob-float {
  0%, 100% { transform: translateX(-50%) translateY(0); }
  50% { transform: translateX(-50%) translateY(-20px); }
}

/* ── Logo ────────────────────────────────────────────────────── */
.login-logo-glow {
  position: absolute;
  inset: -16px;
  border-radius: 50%;
  background: radial-gradient(ellipse, rgba(255,255,255,0.12) 0%, transparent 70%);
  filter: blur(14px);
  animation: logo-pulse 3s ease-in-out infinite;
}
@keyframes logo-pulse {
  0%, 100% { opacity: 0.6; transform: scale(1); }
  50%       { opacity: 1;   transform: scale(1.08); }
}

/* ── Card — frosted glass ─────────────────────────────────────── */
.login-card {
  background: rgba(12, 20, 38, 0.75);
  backdrop-filter: blur(32px) saturate(150%);
  -webkit-backdrop-filter: blur(32px) saturate(150%);
  border: 1px solid rgba(255,255,255,0.10);
  box-shadow:
    0 40px 80px rgba(0,0,0,0.55),
    0 0 0 1px rgba(255,255,255,0.04) inset,
    0 1px 0 rgba(255,255,255,0.08) inset;
}

/* ── Tab indicator ───────────────────────────────────────────── */
.tab-indicator {
  background: linear-gradient(90deg, #00d4ff, #00e5a0);
  box-shadow: 0 0 10px rgba(0,212,255,0.6);
}

/* ── Field groups ─────────────────────────────────────────────── */
.field-group { display: flex; flex-direction: column; gap: 8px; }
.field-label {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  color: rgba(255,255,255,0.45);
}

/* ── Input with glow on focus ────────────────────────────────── */
.input-glow {
  background: rgba(5, 10, 22, 0.7);
  border: 1px solid rgba(255,255,255,0.09);
  color: #e8f0fa;
  transition: border-color 0.2s, box-shadow 0.2s, background 0.2s;
}
.input-glow::placeholder { color: rgba(255,255,255,0.2); }
.input-glow:focus {
  outline: none;
  background: rgba(5, 10, 22, 0.9);
  border-color: rgba(0,212,255,0.55);
  box-shadow: 0 0 0 3px rgba(0,212,255,0.12), 0 0 16px rgba(0,212,255,0.08);
}
.input-glow:hover:not(:focus) {
  border-color: rgba(255,255,255,0.15);
}

/* ── Remember me ─────────────────────────────────────────────── */
.remember-off {
  background: rgba(255,255,255,0.06);
  border: 1px solid rgba(255,255,255,0.12);
  color: transparent;
}
.remember-off:hover {
  border-color: rgba(0,212,255,0.4);
}
.remember-on {
  background: rgba(0,212,255,0.15);
  border: 1px solid rgba(0,212,255,0.5);
  color: #00d4ff;
  box-shadow: 0 0 8px rgba(0,212,255,0.2);
}

/* ── Error banner ─────────────────────────────────────────────── */
.error-banner {
  background: rgba(251,113,133,0.1);
  border: 1px solid rgba(251,113,133,0.3);
  color: #ff8fa3;
  box-shadow: 0 0 20px rgba(251,113,133,0.08);
  animation: error-appear 0.3s ease;
}
@keyframes error-appear {
  from { opacity: 0; }
  to   { opacity: 1; }
}

/* ── Submit button with outer glow ──────────────────────────── */
.btn-glow-wrap {
  position: relative;
}
.btn-glow-wrap::before {
  content: '';
  position: absolute;
  inset: -2px;
  border-radius: 14px;
  background: linear-gradient(135deg, #0077aa, #00d4ff, #00e5a0);
  opacity: 0.4;
  filter: blur(8px);
  transition: opacity 0.3s;
  z-index: 0;
}
.btn-glow-wrap:hover::before {
  opacity: 0.7;
}
.submit-btn {
  position: relative;
  z-index: 1;
  background: linear-gradient(135deg, #006699 0%, #00b8e0 55%, #00cc90 100%);
  color: #fff;
  letter-spacing: 0.02em;
  box-shadow: 0 4px 20px rgba(0,180,230,0.3);
}
.submit-btn:hover {
  box-shadow: 0 6px 28px rgba(0,200,255,0.45);
}
.btn-shine {
  background: linear-gradient(135deg, rgba(255,255,255,0.08) 0%, rgba(255,255,255,0.15) 50%, rgba(255,255,255,0.04) 100%);
}

/* ── API Docs button ──────────────────────────────────────────── */
.api-docs-btn {
  background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.09);
  color: rgba(255,255,255,0.5);
  backdrop-filter: blur(8px);
}
.api-docs-btn:hover {
  background: rgba(0,212,255,0.07);
  border-color: rgba(0,212,255,0.25);
  color: rgba(0,212,255,0.85);
  box-shadow: 0 0 16px rgba(0,212,255,0.08);
}

/* ── Shake animation ─────────────────────────────────────────── */
.error-shake { animation: shake 0.45s ease; }
@keyframes shake {
  0%,100% { transform: translateX(0); }
  15%     { transform: translateX(-7px); }
  40%     { transform: translateX(6px); }
  65%     { transform: translateX(-4px); }
  85%     { transform: translateX(3px); }
}
</style>

