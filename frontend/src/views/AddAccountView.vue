<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { Github, Copy, CheckCircle2, ExternalLink, ArrowLeft, Loader2, Zap } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import { useToast } from '@/composables/useToast.js'
import { copyText } from '@/composables/useClipboard.js'
import { useAccountsStore } from '@/stores/accounts.js'

const { success, error: toastError } = useToast()
const router = useRouter()
const accountsStore = useAccountsStore()
const phase = ref('idle') // idle | loading | waiting | success | error
const deviceData = ref(null)
const errorMsg = ref('')
const codeCopied = ref(false)
const polling = ref(null)

async function startDeviceFlow() {
  phase.value = 'loading'; errorMsg.value = ''
  try {
    const r = await api.startDeviceFlow()
    deviceData.value = r.data
    phase.value = 'waiting'
    // 自动复制验证码
    try {
      await copyText(r.data.user_code)
      codeCopied.value = true; success('验证码已自动复制，请前往 GitHub 粘贴')
      setTimeout(() => codeCopied.value = false, 3000)
    } catch { /* 剪贴板权限不足时静默失败，用户可手动复制 */ }
    startPolling(r.data.device_code)
  } catch (e) {
    errorMsg.value = e?.response?.data?.detail || '启动失败，请重试'
    phase.value = 'error'
  }
}

function startPolling(deviceCode) {
  let attempts = 0; const maxAttempts = 60
  polling.value = setInterval(async () => {
    attempts++
    if (attempts >= maxAttempts) { clearInterval(polling.value); phase.value = 'error'; errorMsg.value = '授权超时，请重新开始'; return }
    try {
      const r = await api.pollDeviceFlow(deviceCode)
      if (r.data.status === 'success') {
        clearInterval(polling.value); phase.value = 'success'
        accountsStore.invalidate()  // preload fresh data in background
      } else if (r.data.status === 'error') {
        clearInterval(polling.value)
        phase.value = 'error'
        errorMsg.value = r.data.message || '授权失败，请重试'
      }
    } catch (e) {
      const status = e?.response?.status
      if (status === 404) {
        // Session lost (server restarted) — stop polling and ask user to restart
        clearInterval(polling.value)
        phase.value = 'error'
        errorMsg.value = '会话已过期，请重新开始授权流程'
      }
      // Other errors (network hiccup) — keep polling
    }
  }, 5000)
}

async function copyCode(code) {
  try {
    await copyText(code)
    codeCopied.value = true; success('验证码已复制'); setTimeout(() => codeCopied.value = false, 2500)
  } catch { toastError('复制失败，请手动复制') }
}

function reset() {
  if (polling.value) clearInterval(polling.value)
  phase.value = 'idle'; deviceData.value = null; errorMsg.value = ''
}
</script>

<template>
  <div class="max-w-xl mx-auto animate-fade-in">
    <button @click="router.push('/accounts')"
      class="flex items-center gap-2 text-sm text-white/25 hover:text-white/60 transition-colors mb-7">
      <ArrowLeft class="w-4 h-4" />返回账号列表
    </button>

    <div class="rounded-2xl overflow-hidden"
      style="background:rgba(15,24,41,0.85); border:1px solid rgba(255,255,255,0.07); box-shadow:0 24px 60px rgba(0,0,0,0.4);">

      <!-- Header -->
      <div class="px-7 py-6" style="border-bottom:1px solid rgba(255,255,255,0.05); background:rgba(0,0,0,0.2);">
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl flex items-center justify-center"
            style="background:#0d1117; border:1px solid rgba(255,255,255,0.1);">
            <Github class="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 class="text-lg font-bold text-white tracking-tight">添加 Copilot 账号</h1>
            <p class="text-sm text-white/30 mt-0.5">通过 GitHub Device Flow 安全授权</p>
          </div>
        </div>
      </div>

      <div class="p-7">

        <!-- Idle state -->
        <div v-if="phase === 'idle'" class="space-y-6">
          <div class="space-y-3.5">
            <div v-for="(s, i) in [
              {num:1, text:'系统申请 GitHub 验证码'},
              {num:2, text:'在 GitHub 输入验证码完成授权'},
              {num:3, text:'账号自动加入共享池，即刻生效'},
            ]" :key="i" class="flex items-center gap-4">
              <span class="w-7 h-7 rounded-lg flex items-center justify-center text-xs font-bold flex-shrink-0"
                style="background:rgba(0,212,255,0.1); border:1px solid rgba(0,212,255,0.2); color:#00d4ff;">{{ s.num }}</span>
              <span class="text-sm text-white/60">{{ s.text }}</span>
            </div>
          </div>
          <button @click="startDeviceFlow"
            class="w-full flex items-center justify-center gap-3 py-4 rounded-xl text-sm font-bold transition-all"
            style="background:linear-gradient(135deg, #1a2030 0%, #1e2840 100%); border:1px solid rgba(255,255,255,0.1); color:white;"
            @mouseover="$event.currentTarget.style.borderColor='rgba(255,255,255,0.2)'"
            @mouseout="$event.currentTarget.style.borderColor='rgba(255,255,255,0.1)'">
            <Github class="w-5 h-5" />开始 GitHub 授权
          </button>
        </div>

        <!-- Loading -->
        <div v-else-if="phase === 'loading'" class="py-12 text-center space-y-4">
          <div class="relative inline-flex">
            <div class="w-14 h-14 rounded-2xl flex items-center justify-center"
              style="background:rgba(0,212,255,0.08); border:1px solid rgba(0,212,255,0.2);">
              <Loader2 class="w-7 h-7 animate-spin" style="color:#00d4ff;" />
            </div>
          </div>
          <p class="text-white/40 text-sm">正在获取验证码…</p>
        </div>

        <!-- Waiting -->
        <div v-else-if="phase === 'waiting'" class="space-y-6">
          <!-- Code display -->
          <div class="text-center space-y-4">
            <p class="text-xs text-white/35 uppercase tracking-widest">在 GitHub 输入此验证码</p>
            <div class="flex items-center justify-center gap-4">
              <!-- The code itself -->
              <div class="relative">
                <div class="rounded-xl px-8 py-5 select-all cursor-blink"
                  style="background:rgba(0,0,0,0.4); border:1px solid rgba(0,212,255,0.25); box-shadow:0 0 24px rgba(0,212,255,0.08);">
                  <span class="text-4xl font-mono font-bold tracking-[0.25em] text-white">{{ deviceData?.user_code }}</span>
                </div>
              </div>
              <button @click="copyCode(deviceData.user_code)"
                class="p-3.5 rounded-xl transition-all"
                style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08);"
                @mouseover="$event.currentTarget.style.background='rgba(255,255,255,0.08)'"
                @mouseout="$event.currentTarget.style.background='rgba(255,255,255,0.04)'">
                <CheckCircle2 v-if="codeCopied" class="w-5 h-5" style="color:#00e5a0;" />
                <Copy v-else class="w-5 h-5 text-white/40" />
              </button>
            </div>
          </div>

          <!-- Open GitHub link -->
          <a :href="deviceData?.verification_uri || 'https://github.com/login/device'" target="_blank"
            class="flex items-center justify-center gap-2.5 py-3.5 rounded-xl text-sm font-semibold transition-all"
            style="background:#0d1117; border:1px solid rgba(255,255,255,0.12); color:rgba(255,255,255,0.7);"
            @mouseover="$event.currentTarget.style.borderColor='rgba(255,255,255,0.2)'; $event.currentTarget.style.color='white'"
            @mouseout="$event.currentTarget.style.borderColor='rgba(255,255,255,0.12)'; $event.currentTarget.style.color='rgba(255,255,255,0.7)'">
            <ExternalLink class="w-4 h-4" />github.com/login/device
          </a>

          <!-- Polling status -->
          <div class="flex items-center gap-3 rounded-xl px-5 py-3.5"
            style="background:rgba(0,212,255,0.04); border:1px solid rgba(0,212,255,0.1);">
            <Loader2 class="w-4 h-4 animate-spin flex-shrink-0" style="color:#00d4ff;" />
            <span class="text-sm text-white/40">等待 GitHub 授权确认…</span>
          </div>

          <button @click="reset" class="w-full text-sm text-white/20 hover:text-white/50 transition-colors py-2.5">
            取消
          </button>
        </div>

        <!-- Success -->
        <div v-else-if="phase === 'success'" class="py-10 text-center space-y-6">
          <div class="relative inline-flex">
            <div class="w-20 h-20 rounded-2xl flex items-center justify-center"
              style="background:rgba(0,229,160,0.1); border:1px solid rgba(0,229,160,0.25); box-shadow:0 0 32px rgba(0,229,160,0.12);">
              <Zap class="w-10 h-10" style="color:#00e5a0;" />
            </div>
          </div>
          <div>
            <p class="text-xl font-bold text-white">授权成功！</p>
            <p class="text-sm text-white/35 mt-1.5">账号已加入共享池，额度即刻生效</p>
          </div>
          <div class="flex gap-3">
            <button @click="router.push({ path: '/accounts', query: { fresh: '1' } })"
              class="flex-1 py-3.5 rounded-xl text-sm font-bold transition-all"
              style="background:linear-gradient(135deg, #0077aa, #00d4ff); color:#070b14;">
              查看账号列表
            </button>
            <button @click="reset"
              class="flex-1 py-3.5 rounded-xl text-sm font-medium transition-all"
              style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); color:rgba(255,255,255,0.5);">
              继续添加
            </button>
          </div>
        </div>

        <!-- Error -->
        <div v-else-if="phase === 'error'" class="py-10 text-center space-y-5">
          <div class="w-16 h-16 rounded-2xl flex items-center justify-center mx-auto"
            style="background:rgba(251,113,133,0.08); border:1px solid rgba(251,113,133,0.2);">
            <span class="text-3xl">⚠️</span>
          </div>
          <div>
            <p class="text-lg font-bold text-white">出现错误</p>
            <p class="text-sm mt-1.5" style="color:#fb7185;">{{ errorMsg }}</p>
          </div>
          <button @click="reset"
            class="px-8 py-3 rounded-xl text-sm font-bold transition-all"
            style="background:linear-gradient(135deg, #0077aa, #00d4ff); color:#070b14;">
            重新开始
          </button>
        </div>

      </div>
    </div>
  </div>
</template>
