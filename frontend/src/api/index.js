import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 自动注入 session token
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('hub_session_token')
  if (token) config.headers['X-Session-Token'] = token
  return config
})

// ── User Auth ─────────────────────────────────────────────────────────────────
export const register = (data) => api.post('/auth/user/register', data)
export const login = (data) => api.post('/auth/user/login', data)
export const getMe = () => api.get('/auth/user/me')
export const getAccountStatus = () => api.get('/auth/user/account-status')
export const logout = () => api.post('/auth/user/logout')

// ── GitHub Device Flow ────────────────────────────────────────────────────────
export const startDeviceFlow = () => api.post('/auth/device/start')
export const pollDeviceFlow = (deviceCode) => api.get(`/auth/device/poll/${deviceCode}`)
export const listGithubAccounts = () => api.get('/auth/accounts')
export const deleteGithubAccount = (id) => api.delete(`/auth/accounts/${id}`)
export const permanentDeleteGithubAccount = (id) => api.delete(`/auth/accounts/${id}/permanent`)
export const enableGithubAccount = (id) => api.post(`/auth/accounts/${id}/enable`)

// ── API Keys (session auth) ───────────────────────────────────────────────────
export const createApiKey = (data) => api.post('/keys/create', data)
export const listMyKeys = () => api.get('/keys/me')
export const resetKey = (keyId) => api.post(`/keys/${keyId}/reset`)
export const disableKey = (keyId) => api.post(`/keys/${keyId}/disable`)
export const enableKey  = (keyId) => api.post(`/keys/${keyId}/enable`)
export const getKeyStats = (keyId, days = 14) => api.get(`/keys/${keyId}/stats`, { params: { days } })
export const deleteKey = (keyId) => api.delete(`/keys/${keyId}`)

// ── Dashboard ─────────────────────────────────────────────────────────────────
export const getSummary = () => api.get('/dashboard/summary')
export const getAccountsUsage = () => api.get('/dashboard/accounts/usage')
export const getUsersUsage = (days = 30) => api.get('/dashboard/users/usage', { params: { days } })
export const getAccountsLocalUsage = (days = 30) =>
  api.get('/dashboard/accounts/local-usage', { params: { days } })
export const getDailyTrends = (days = 14) =>
  api.get('/dashboard/trends/daily', { params: { days } })
export const getProvidersUsage = (days = 30) =>
  api.get('/dashboard/providers/usage', { params: { days } })
export const getUsersExtUsage = (days = 30) =>
  api.get('/dashboard/users/ext-usage', { params: { days } })
export const getUsersModelBreakdown = (days = 30) =>
  api.get('/dashboard/users/model-breakdown', { params: { days } })
export const getCopilotModelUsage = (days = 30) =>
  api.get('/dashboard/copilot/model-usage', { params: { days } })
export const getProvidersModelUsage = (days = 30) =>
  api.get('/dashboard/providers/model-usage', { params: { days } })
export const getAccountsModelBreakdown = (days = 30) =>
  api.get('/dashboard/accounts/model-breakdown', { params: { days } })
export const getHourlyToday = () => api.get('/dashboard/hourly-today')
export const getHourly48h = () => api.get('/dashboard/hourly-48h')
export const getLogs = (params) => api.get('/dashboard/logs', { params })

// ── Hub ───────────────────────────────────────────────────────────────────────
export const getAvailableModels = () => api.get('/hub/models')
export const getModelsInfo = () => api.get('/hub/models/info')
export const getHubProviders = () => api.get('/hub/providers')
export const adminListUsers = () => api.get('/admin/users')
export const adminDeleteUser = (id) => api.delete(`/admin/users/${id}`)
export const adminUpdateUser = (id, data) => api.patch(`/admin/users/${id}`, data)
export const adminToggleAdmin = (id) => api.post(`/admin/users/${id}/toggle-admin`)
export const adminListKeys = () => api.get('/admin/keys')
export const adminDeleteKey = (id) => api.delete(`/admin/keys/${id}`)
export const adminSetKeyScope = (id, scope) => api.patch(`/admin/keys/${id}/scope`, { scope })
export const adminListAccounts = () => api.get('/admin/accounts')
export const adminDeleteAccount = (id) => api.delete(`/admin/accounts/${id}`)
export const adminGetSettings = () => api.get('/admin/settings')
export const adminCreateUser = (data) => api.post('/admin/users', data)
export const getRegistrationStatus = () => api.get('/auth/user/registration-status')
export const adminUpdateSettings = (data) => api.put('/admin/settings', data)
export const adminTestProxy = (url = 'https://www.google.com') => api.post(`/admin/settings/test-proxy?url=${encodeURIComponent(url)}`)
export const adminRestartService = () => api.post('/admin/restart')
export const adminGetLogs = (params = {}) => api.get('/admin/logs', { params })
export const adminTestAccount = (id) => api.post(`/admin/accounts/${id}/test`)
export const updateProfile = (data) => api.patch('/auth/user/profile', data)

export const signInstallToken = (api_key) => api.post('/install/sign', { api_key })

export default api
