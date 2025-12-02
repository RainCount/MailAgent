import { defineStore } from 'pinia'
import { ref } from 'vue'
import { apiClient } from '@/api/client'

export const useAuthStore = defineStore('auth', () => {
  const loggedIn = ref(false)
  const hasChecked = ref(false)
  const loading = ref(false)
  const deviceFlow = ref({
    flowId: null,
    userCode: null,
    verificationUri: null,
    message: null,
    status: 'idle',
    error: null,
    interval: 5,
    expiresIn: 900,
  })

  async function checkStatus() {
    try {
      const res = await apiClient.getAuthStatus()
      loggedIn.value = !!res?.logged_in
      hasChecked.value = true
      return loggedIn.value
    } catch {
      loggedIn.value = false
      hasChecked.value = true
      return false
    }
  }

  async function ensureStatus() {
    if (hasChecked.value) return loggedIn.value
    return await checkStatus()
  }

  async function startLogin() {
    loading.value = true
    deviceFlow.value = { ...deviceFlow.value, status: 'starting', error: null }
    try {
      const res = await apiClient.startDeviceCode()
      if (res?.logged_in) {
        loggedIn.value = true
        deviceFlow.value.status = 'succeeded'
        return true
      }
      deviceFlow.value = {
        flowId: res.flow_id,
        userCode: res.user_code,
        verificationUri: res.verification_uri,
        message: res.message,
        status: 'pending',
        error: null,
        interval: res.interval || 5,
        expiresIn: res.expires_in || 900,
      }
      return false
    } catch (e) {
      deviceFlow.value.status = 'failed'
      deviceFlow.value.error = e.message || 'failed_to_start_device_flow'
      return false
    } finally {
      loading.value = false
    }
  }

  async function pollLogin() {
    if (!deviceFlow.value.flowId) return 'idle'
    try {
      const res = await apiClient.pollDeviceFlow(deviceFlow.value.flowId)
      deviceFlow.value.status = res.status
      if (res.status === 'succeeded') {
        loggedIn.value = true
      }
      if (res.status === 'failed') {
        deviceFlow.value.error = res.error || 'login_failed'
      }
      return res.status
    } catch (e) {
      deviceFlow.value.status = 'failed'
      deviceFlow.value.error = e.message
      return 'failed'
    }
  }

  async function logout() {
    try {
      await apiClient.logout()
    } catch {
      // ignore
    } finally {
      loggedIn.value = false
      hasChecked.value = false
      deviceFlow.value = {
        flowId: null,
        userCode: null,
        verificationUri: null,
        message: null,
        status: 'idle',
        error: null,
        interval: 5,
        expiresIn: 900,
      }
    }
  }

  return {
    loggedIn,
    hasChecked,
    loading,
    deviceFlow,
    checkStatus,
    ensureStatus,
    startLogin,
    pollLogin,
    logout,
  }
})
