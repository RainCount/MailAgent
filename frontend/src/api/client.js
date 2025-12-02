/**
 * API Client for Mail Agent Backend
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000'

class ApiClient {
  constructor(baseUrl) {
    this.baseUrl = baseUrl
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseUrl}${endpoint}`
    const config = {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
    }

    try {
      const response = await fetch(url, config)
      const contentType = response.headers.get('content-type') || ''
      const isJson = contentType.includes('application/json')
      const payload = isJson ? await response.json() : await response.text()

      if (!response.ok) {
        const detail = isJson ? payload?.detail || payload?.error : payload
        const err = new Error(detail || 'Request failed')
        // Surface login_required for auth handling
        if (
          (isJson &&
            (payload?.detail === 'login_required' || payload?.error === 'login_required')) ||
          detail === 'login_required'
        ) {
          err.code = 'login_required'
        }
        throw err
      }

      return payload
    } catch (error) {
      console.error('API request failed:', error)
      throw error
    }
  }

  // Auth
  async getAuthStatus() {
    return this.request('/api/auth/status', { method: 'GET' })
  }

  async startDeviceCode() {
    return this.request('/api/auth/device-code', { method: 'POST' })
  }

  async pollDeviceFlow(flowId) {
    return this.request(`/api/auth/flow/${flowId}`, { method: 'GET' })
  }

  async logout() {
    return this.request('/api/auth/logout', { method: 'POST' })
  }

  // Email operations
  async syncEmails(folderId = 'inbox', { force = false } = {}) {
    return this.request('/api/sync', {
      method: 'POST',
      body: JSON.stringify({ folder_id: folderId, force }),
    })
  }

  async listEmails(params = {}) {
    const queryString = new URLSearchParams(params).toString()
    return this.request(`/api/emails?${queryString}`)
  }

  async emailStats(params = {}) {
    const queryString = new URLSearchParams(params).toString()
    return this.request(`/api/email_stats?${queryString}`)
  }

  async getEmail(messageId) {
    return this.request(`/api/emails/${messageId}`)
  }

  async markEmailRead(messageId, isRead = true) {
    return this.request(`/api/emails/${messageId}/read`, {
      method: 'POST',
      body: JSON.stringify({ is_read: !!isRead }),
    })
  }

  async classifyEmail(messageId) {
    return this.request(`/api/classify/${messageId}`, { method: 'POST' })
  }

  // Backwards-compatible alias used by UI components that call the older
  // method name `reclassifyEmail` (moved from detail -> preview). Keep this
  // here to avoid breaking callers and map to the same backend endpoint.
  async reclassifyEmail(messageId) {
    return this.classifyEmail(messageId)
  }

  async reprocessEmail(messageId, { force = true } = {}) {
    const url = new URL(`${this.baseUrl}/api/reprocess/${messageId}`)
    if (force) url.searchParams.set('force', 'true')
    return this.request(url.pathname + url.search, { method: 'POST' })
  }

  // Compatibility wrapper for older UI call `forceReingestEmail` which used
  // to trigger a force re-ingest + classify. Map to reprocessEmail with
  // force=true so the preview action works regardless of which name is used.
  async forceReingestEmail(messageId) {
    return this.reprocessEmail(messageId, { force: true })
  }

  // Categories
  async listCategories() {
    return this.request('/api/categories')
  }

  async createCategory(name, color = 'preset0') {
    return this.request('/api/categories', {
      method: 'POST',
      body: JSON.stringify({ name, color }),
    })
  }

  // Chat
  async chat(message, history = []) {
    return this.request('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ message, history }),
    })
  }

  // Profile
  async updateProfile(text, entities = [], relations = []) {
    return this.request('/api/profile', {
      method: 'POST',
      body: JSON.stringify({ text, entities, relations }),
    })
  }

  // Feedback
  async submitFeedback({
    message_id,
    categories = undefined,
    priority = undefined,
    need_reply = undefined,
    recommended_actions = undefined,
    like_topics = undefined,
    dislike_topics = undefined,
    note = undefined,
  }) {
    return this.request('/api/feedback', {
      method: 'POST',
      body: JSON.stringify({
        message_id,
        categories,
        priority,
        need_reply,
        recommended_actions,
        like_topics,
        dislike_topics,
        note,
      }),
    })
  }
}

export const apiClient = new ApiClient(API_BASE_URL)
