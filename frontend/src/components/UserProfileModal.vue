<script setup>
import { ref, watch } from 'vue'
import { X, Check, User } from 'lucide-vue-next'
import * as api from '@/api/index.js'
import { useAuthStore } from '@/stores/auth.js'
import { useToast } from '@/composables/useToast.js'

const props = defineProps({ modelValue: Boolean })
const emit = defineEmits(['update:modelValue'])

const auth = useAuthStore()
const { success, error: toastError } = useToast()

const form = ref({ display_name: '', current_password: '', new_password: '', confirm_password: '' })
const loading = ref(false)
const passwordError = ref('')

watch(() => props.modelValue, (v) => {
  if (v) {
    form.value = { display_name: auth.displayName || '', current_password: '', new_password: '', confirm_password: '' }
    passwordError.value = ''
  }
})

function close() { emit('update:modelValue', false) }

async function save() {
  passwordError.value = ''
  if (form.value.new_password && form.value.new_password !== form.value.confirm_password) {
    passwordError.value = '两次密码输入不一致'
    return
  }
  if (form.value.new_password && !form.value.current_password) {
    passwordError.value = '修改密码需要输入当前密码'
    return
  }
  loading.value = true
  try {
    const payload = {}
    if (form.value.display_name !== undefined) payload.display_name = form.value.display_name
    if (form.value.new_password) {
      payload.new_password = form.value.new_password
      payload.current_password = form.value.current_password
    }
    await api.updateProfile(payload)
    await auth.fetchMe()
    success('个人信息已更新')
    close()
  } catch (e) {
    const msg = e?.response?.data?.detail || '更新失败'
    if (msg.includes('密码')) passwordError.value = msg
    else toastError(msg)
  } finally { loading.value = false }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="modelValue" class="fixed inset-0 z-50 flex items-center justify-center p-4"
        style="background:rgba(0,0,0,0.6); backdrop-filter:blur(8px);"
        @click.self="close">
        <div class="w-full max-w-md rounded-2xl p-6 space-y-5"
          style="background:rgba(15,24,41,0.98); border:1px solid rgba(255,255,255,0.1); box-shadow:0 24px 80px rgba(0,0,0,0.6);">
          <!-- Header -->
          <div class="flex items-center justify-between">
            <div class="flex items-center gap-3">
              <div class="w-9 h-9 rounded-xl flex items-center justify-center"
                style="background:rgba(0,212,255,0.12); border:1px solid rgba(0,212,255,0.2);">
                <User class="w-4 h-4" style="color:#00d4ff;" />
              </div>
              <h3 class="text-lg font-bold text-white">个人设置</h3>
            </div>
            <button @click="close" class="p-1.5 rounded-lg transition-colors text-white/30 hover:text-white/70 hover:bg-white/5">
              <X class="w-4 h-4" />
            </button>
          </div>

          <!-- Form -->
          <div class="space-y-4">
            <div>
              <label class="block text-xs text-white/40 mb-1.5 font-medium">昵称</label>
              <input v-model="form.display_name" type="text" :placeholder="auth.username"
                class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
            </div>
            <div class="pt-2 border-t" style="border-color:rgba(255,255,255,0.06);">
              <p class="text-xs text-white/25 mb-3 font-medium">修改密码（可选）</p>
              <div class="space-y-3">
                <input v-model="form.current_password" type="password" placeholder="当前密码"
                  class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
                <input v-model="form.new_password" type="password" placeholder="新密码"
                  class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
                <input v-model="form.confirm_password" type="password" placeholder="确认新密码"
                  class="input-dark w-full px-4 py-2.5 rounded-xl text-sm" />
              </div>
              <p v-if="passwordError" class="text-xs mt-2" style="color:#fb7185;">{{ passwordError }}</p>
            </div>
          </div>

          <!-- Actions -->
          <div class="flex gap-3 pt-1">
            <button @click="close" class="flex-1 py-2.5 rounded-xl text-sm font-medium transition-all text-white/40"
              style="background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.06);">
              取消
            </button>
            <button @click="save" :disabled="loading"
              class="flex-1 py-2.5 rounded-xl text-sm font-semibold transition-all flex items-center justify-center gap-2"
              :class="loading ? 'opacity-40 pointer-events-none' : ''"
              style="background:linear-gradient(135deg,#00d4ff,#0099cc); color:#000;">
              <Check class="w-4 h-4" v-if="!loading" />
              {{ loading ? '保存中…' : '保存' }}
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
</style>
