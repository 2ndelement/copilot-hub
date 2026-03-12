import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

const LS_KEY = 'copilot_hub_api_key'
const LS_USER = 'copilot_hub_username'

export const useApiKeyStore = defineStore('apiKey', () => {
  const apiKey = ref(localStorage.getItem(LS_KEY) || '')
  const username = ref(localStorage.getItem(LS_USER) || '')

  const hasKey = computed(() => !!apiKey.value)

  function setKey(key, name) {
    apiKey.value = key
    username.value = name
    localStorage.setItem(LS_KEY, key)
    localStorage.setItem(LS_USER, name)
  }

  function clearKey() {
    apiKey.value = ''
    username.value = ''
    localStorage.removeItem(LS_KEY)
    localStorage.removeItem(LS_USER)
  }

  return { apiKey, username, hasKey, setKey, clearKey }
})
