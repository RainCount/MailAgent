import { defineStore } from 'pinia'
import { ref } from 'vue'
import { apiClient } from '@/api/client'

/**
 * Cache profile status check to avoid repeated network calls.
 */
export const useProfileStore = defineStore('profile', () => {
  const initialized = ref(null) // null = unknown; boolean afterwards
  const checked = ref(false)
  const checking = ref(false)
  const lastError = ref(null)

  /**
   * Ensure we only check once per session. Returns true if this is the first check executed by this store instance.
   */
  async function ensureChecked() {
    if (checked.value || checking.value) return false
    checking.value = true
    lastError.value = null
    try {
      const status = await apiClient.request('/api/profile/status')
      initialized.value = !!status?.initialized
    } catch (e) {
      // Swallow errors; leave initialized as null
      lastError.value = e?.message || 'profile_status_failed'
    } finally {
      checked.value = true
      checking.value = false
    }
    return true
  }

  return { initialized, checked, checking, lastError, ensureChecked }
})
