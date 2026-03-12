<!-- Beautiful confirmation modal — replaces window.confirm() -->
<template>
  <Teleport to="body">
    <Transition name="confirm-fade">
      <div v-if="state.visible" class="confirm-overlay" @click.self="resolve(false)">
        <Transition name="confirm-scale">
          <div v-if="state.visible" class="confirm-box">
            <!-- Icon -->
            <div class="confirm-icon" :class="`confirm-icon-${state.type}`">
              <svg v-if="state.type==='danger'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z"/>
              </svg>
              <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path stroke-linecap="round" stroke-linejoin="round" d="M9.879 7.519c1.171-1.025 3.071-1.025 4.242 0 1.172 1.025 1.172 2.687 0 3.712-.203.179-.43.326-.67.442-.745.361-1.45.999-1.45 1.827v.75M21 12a9 9 0 11-18 0 9 9 0 0118 0zm-9 5.25h.008v.008H12v-.008z"/>
              </svg>
            </div>
            <div class="confirm-content">
              <p v-if="state.title" class="confirm-title">{{ state.title }}</p>
              <p class="confirm-message">{{ state.message }}</p>
            </div>
            <div class="confirm-actions">
              <button class="confirm-btn confirm-cancel" @click="resolve(false)">{{ state.cancelText }}</button>
              <button class="confirm-btn confirm-ok" :class="`confirm-ok-${state.type}`" @click="resolve(true)">{{ state.okText }}</button>
            </div>
          </div>
        </Transition>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
import { reactive } from 'vue'

const state = reactive({
  visible: false,
  title: '',
  message: '',
  okText: '确认',
  cancelText: '取消',
  type: 'default', // 'default' | 'danger'
  _resolve: null,
})

function show({ title = '', message, okText = '确认', cancelText = '取消', type = 'default' }) {
  return new Promise(res => {
    Object.assign(state, { visible: true, title, message, okText, cancelText, type, _resolve: res })
  })
}

function resolve(val) {
  state.visible = false
  state._resolve?.(val)
}

defineExpose({ show })
</script>

<style scoped>
.confirm-overlay {
  position: fixed; inset: 0; z-index: 10000;
  background: rgba(5, 10, 25, 0.75);
  backdrop-filter: blur(6px);
  display: flex; align-items: center; justify-content: center;
  padding: 16px;
}
.confirm-box {
  background: rgba(20, 28, 50, 0.98);
  border: 1px solid rgba(255,255,255,0.1);
  border-radius: 18px;
  padding: 28px 28px 22px;
  max-width: 380px; width: 100%;
  box-shadow: 0 24px 80px rgba(0,0,0,0.6);
  display: flex; flex-direction: column; gap: 16px;
}
.confirm-icon {
  width: 48px; height: 48px; border-radius: 14px;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.confirm-icon svg { width: 26px; height: 26px; }
.confirm-icon-danger  { background: rgba(239,68,68,0.15); color: #f87171; }
.confirm-icon-default { background: rgba(99,102,241,0.15); color: #818cf8; }

.confirm-content { display: flex; flex-direction: column; gap: 6px; }
.confirm-title   { font-size: 16px; font-weight: 700; color: rgba(255,255,255,0.9); }
.confirm-message { font-size: 14px; color: rgba(255,255,255,0.55); line-height: 1.6; }

.confirm-actions { display: flex; gap: 10px; margin-top: 4px; }
.confirm-btn {
  flex: 1; padding: 11px 16px; border-radius: 10px;
  font-size: 14px; font-weight: 600; cursor: pointer; border: none;
  transition: all 0.18s cubic-bezier(0.175,0.885,0.32,1.275);
}
.confirm-btn:active { transform: scale(0.96); }

.confirm-cancel {
  background: rgba(255,255,255,0.07);
  color: rgba(255,255,255,0.6);
  border: 1px solid rgba(255,255,255,0.1);
}
.confirm-cancel:hover { background: rgba(255,255,255,0.12); color: rgba(255,255,255,0.9); }

.confirm-ok         { background: rgba(99,102,241,0.8); color: #fff; }
.confirm-ok:hover   { background: rgba(99,102,241,1); box-shadow: 0 0 20px rgba(99,102,241,0.4); }
.confirm-ok-danger  { background: rgba(239,68,68,0.8); }
.confirm-ok-danger:hover { background: rgba(239,68,68,1); box-shadow: 0 0 20px rgba(239,68,68,0.4); }

/* Transitions */
.confirm-fade-enter-active, .confirm-fade-leave-active { transition: opacity 0.25s; }
.confirm-fade-enter-from, .confirm-fade-leave-to { opacity: 0; }
.confirm-scale-enter-active { transition: all 0.3s cubic-bezier(0.175,0.885,0.32,1.275); }
.confirm-scale-leave-active { transition: all 0.2s ease; }
.confirm-scale-enter-from { opacity: 0; transform: scale(0.85) translateY(20px); }
.confirm-scale-leave-to   { opacity: 0; transform: scale(0.9); }
</style>
