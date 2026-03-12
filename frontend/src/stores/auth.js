import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import * as api from '@/api/index.js'

const LS_TOKEN = 'hub_session_token'
const LS_USER  = 'hub_user_info'

export const useAuthStore = defineStore('auth', () => {
  const sessionToken = ref(localStorage.getItem(LS_TOKEN) || '')
  const user = ref(JSON.parse(localStorage.getItem(LS_USER) || 'null'))

  const isLoggedIn  = computed(() => !!sessionToken.value && !!user.value)
  const isAdmin     = computed(() => user.value?.is_admin ?? false)
  const username    = computed(() => user.value?.username ?? '')
  const displayName = computed(() => user.value?.display_name ?? user.value?.username ?? '')
  const userId      = computed(() => user.value?.user_id ?? null)

  function _persist(token, userInfo) {
    sessionToken.value = token
    user.value = userInfo
    localStorage.setItem(LS_TOKEN, token)
    localStorage.setItem(LS_USER, JSON.stringify(userInfo))
  }

  async function loginWithResponse(data) {
    _persist(data.session_token, {
      user_id: data.user_id,
      username: data.username,
      display_name: data.display_name,
      is_admin: data.is_admin,
    })
  }

  async function fetchMe() {
    try {
      const res = await api.getMe()
      user.value = {
        user_id: res.data.user_id,
        username: res.data.username,
        display_name: res.data.display_name,
        is_admin: res.data.is_admin,
      }
      localStorage.setItem(LS_USER, JSON.stringify(user.value))
    } catch {
      clear()
    }
  }

  function clear() {
    sessionToken.value = ''
    user.value = null
    localStorage.removeItem(LS_TOKEN)
    localStorage.removeItem(LS_USER)
  }

  async function doLogout() {
    try { await api.logout() } catch {}
    clear()
  }

  return { sessionToken, user, isLoggedIn, isAdmin, username, displayName, userId,
           loginWithResponse, fetchMe, clear, doLogout }
})
