import { ref } from 'vue'

// Global ref to ConfirmDialog instance
export const confirmDialogRef = ref(null)

export function useConfirm() {
  async function confirm(message, { title = '', okText = '确认', cancelText = '取消', type = 'default' } = {}) {
    if (!confirmDialogRef.value) return window.confirm(message) // fallback
    return confirmDialogRef.value.show({ title, message, okText, cancelText, type })
  }
  return { confirm }
}
