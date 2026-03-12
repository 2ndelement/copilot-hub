/**
 * Global accounts store — single source of truth for Copilot account list.
 *
 * Design:
 *  - localStorage cache (persists across page refreshes / tab close)
 *  - One global background timer started at app boot (not per-component)
 *  - Stale-while-revalidate: render cached data instantly, fetch in background
 *  - `invalidate()` forces an immediate background refresh (called after mutations)
 *  - Cache TTL = 60 s for background refresh; localStorage survives page reload
 */
import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import * as api from '@/api/index.js'

const LS_KEY = 'accounts_store_cache'
const BG_INTERVAL = 60_000   // background poll every 60 s

export const useAccountsStore = defineStore('accounts', () => {
  const accounts = ref([])
  const loading = ref(false)   // true only when there's NO cached data at all
  const lastFetched = ref(0)
  let _timer = null
  let _fetchPromise = null    // deduplicate concurrent fetches

  // --- Persistence helpers -------------------------------------------------
  function _readCache() {
    try {
      const raw = localStorage.getItem(LS_KEY)
      if (!raw) return null
      return JSON.parse(raw)
    } catch { return null }
  }

  function _writeCache(data) {
    try {
      localStorage.setItem(LS_KEY, JSON.stringify({ data, ts: Date.now() }))
    } catch {}
  }

  // --- Core fetch -----------------------------------------------------------
  async function _fetch(showSpinner = false) {
    if (_fetchPromise) return _fetchPromise   // deduplicate
    _fetchPromise = (async () => {
      if (showSpinner) loading.value = true
      try {
        const res = await api.getAccountsUsage()
        accounts.value = res.data
        lastFetched.value = Date.now()
        _writeCache(res.data)
      } catch (e) {
        console.error('[accountsStore] fetch error', e)
      } finally {
        loading.value = false
        _fetchPromise = null
      }
    })()
    return _fetchPromise
  }

  // --- Public API -----------------------------------------------------------

  /** Call once at app boot. Loads from cache immediately, then fetches. */
  function init() {
    // Hydrate from localStorage immediately (zero-latency)
    const cached = _readCache()
    if (cached?.data?.length) {
      accounts.value = cached.data
      lastFetched.value = cached.ts || 0
    }

    // Start background fetch (silent if cache is fresh enough)
    const age = Date.now() - (cached?.ts || 0)
    _fetch(age > 120_000)  // show spinner only if cache > 2 min old

    // Global background timer
    if (!_timer) {
      _timer = setInterval(() => _fetch(false), BG_INTERVAL)
    }
  }

  /** Force a background re-fetch (after mutations: toggle, delete, add). */
  function invalidate() {
    return _fetch(false)
  }

  /** Manual refresh (called by user clicking "刷新"). */
  function refresh() {
    return _fetch(accounts.value.length === 0)
  }

  /** Stop background timer (call if needed, e.g. logout). */
  function destroy() {
    if (_timer) { clearInterval(_timer); _timer = null }
  }

  return { accounts, loading, lastFetched, init, invalidate, refresh, destroy }
})
