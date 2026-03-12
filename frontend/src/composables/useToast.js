import { reactive } from 'vue'

const toasts = reactive([])
let _id = 0

function add(msg, type = 'info', duration = 3000) {
  const id = ++_id
  toasts.push({ id, msg, type, closing: false })
  if (duration > 0) {
    setTimeout(() => remove(id), duration)
  }
  return id
}

function remove(id) {
  const item = toasts.find(t => t.id === id)
  if (item) {
    item.closing = true
    setTimeout(() => {
      const idx = toasts.findIndex(t => t.id === id)
      if (idx !== -1) toasts.splice(idx, 1)
    }, 350)
  }
}

export function useToast() {
  return {
    toasts,
    success: (msg, duration) => add(msg, 'success', duration),
    error:   (msg, duration) => add(msg, 'error', 4000),
    warning: (msg, duration) => add(msg, 'warning', duration),
    info:    (msg, duration) => add(msg, 'info', duration),
    remove,
  }
}
