import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { apiClient } from '@/api/client'
import router from '@/router'

export const useEmailStore = defineStore('email', () => {
  const emails = ref([])
  const selectedEmail = ref(null)
  const categories = ref([])
  const loading = ref(false)
  const error = ref(null)
  const currentCategory = ref('All')
  const currentPriority = ref(null)
  const currentUnread = ref(null) // null = all, true = unread only, false = read only (unused)
  const page = ref(1)
  const pageSize = ref(20)
  const hasMore = ref(false)
  const totalCount = ref(0)
  const unreadCount = ref(0)

  // Computed
  // Server-side filtering will be applied; keep alias for compatibility
  const filteredEmails = computed(() => emails.value)

  // Actions
  async function fetchEmails(params = {}) {
    loading.value = true
    error.value = null
    try {
      const q = {
        page: params.page ?? page.value,
        page_size: params.page_size ?? pageSize.value,
      }
      if (params.category) q.category = params.category
      if (params.priority) q.priority = params.priority
      // support unread filter (server-side)
      if (params.is_read !== undefined && params.is_read !== null) q.is_read = params.is_read
      else if (currentUnread.value === true) q.is_read = false
      // Note: Graph API uses isRead eq false to fetch unread; here we use is_read=false to request unread
      const response = await apiClient.listEmails(q)
      emails.value = response.emails || []
      page.value = response.page || q.page
      pageSize.value = response.page_size || q.page_size
      hasMore.value = !!response.has_more
      // refresh stats in parallel with current filters
      try {
        await fetchEmailStats({
          category: q.category,
          priority: q.priority,
        })
      } catch (err) {
        // non-blocking
        console.warn('Refresh stats failed:', err)
      }
    } catch (e) {
      if (e.code === 'login_required') {
        router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
      }
      error.value = e.message
      console.error('Failed to fetch emails:', e)
    } finally {
      loading.value = false
    }
  }

  async function fetchEmailStats(params = {}) {
    try {
      const q = {}
      if (params.category) q.category = params.category
      if (params.priority) q.priority = params.priority
      if (params.is_read !== undefined && params.is_read !== null) q.is_read = params.is_read
      const resp = await apiClient.emailStats(q)
      totalCount.value = Number(resp.total) || 0
      unreadCount.value = Number(resp.unread) || 0
    } catch (e) {
      // keep previous stats on failure
      console.warn('Failed to fetch email stats:', e)
    }
  }

  async function goToPage(p) {
    if (p < 1) p = 1
    page.value = p
    await fetchEmails({
      page: page.value,
      page_size: pageSize.value,
      category: currentCategory.value !== 'All' ? currentCategory.value : undefined,
      priority: currentPriority.value || undefined,
      is_read: currentUnread.value === true ? false : undefined,
    })
  }

  async function nextPage() {
    if (!hasMore.value) return
    await goToPage(page.value + 1)
  }

  async function prevPage() {
    if (page.value <= 1) return
    await goToPage(page.value - 1)
  }

  async function fetchEmailDetail(messageId) {
    loading.value = true
    error.value = null
    try {
      selectedEmail.value = await apiClient.getEmail(messageId)
      // Auto mark as read if not already
      if (selectedEmail.value && selectedEmail.value.isRead === false) {
        try {
          await apiClient.markEmailRead(messageId, true)
          // update local list state optimistically
          const idx = emails.value.findIndex((e) => e.id === messageId)
          if (idx >= 0) emails.value[idx] = { ...emails.value[idx], isRead: true }
          // also reflect in selected
          selectedEmail.value = { ...selectedEmail.value, isRead: true }
        } catch (markErr) {
          // non-blocking
          console.warn('Failed to mark as read:', markErr)
        }
      }
    } catch (e) {
      if (e.code === 'login_required') {
        router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
      }
      error.value = e.message
      console.error('Failed to fetch email detail:', e)
    } finally {
      loading.value = false
    }
  }

  function markRead(id, read = true) {
    const idx = emails.value.findIndex((e) => e.id === id)
    if (idx >= 0) emails.value[idx] = { ...emails.value[idx], isRead: !!read }
    if (selectedEmail.value?.id === id) {
      selectedEmail.value = { ...selectedEmail.value, isRead: !!read }
    }
  }

  async function syncEmails({ force = false } = {}) {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.syncEmails('inbox', { force })
      // Refresh email list after sync
      await fetchEmails()
      return response
    } catch (e) {
      if (e.code === 'login_required') {
        router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
      }
      error.value = e.message
      console.error('Failed to sync emails:', e)
      throw e
    } finally {
      loading.value = false
    }
  }

  async function fetchCategories() {
    try {
      const response = await apiClient.listCategories()
      categories.value = response.categories || []
    } catch (e) {
      if (e.code === 'login_required') {
        router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
      }
      console.error('Failed to fetch categories:', e)
    }
  }

  async function setCategory(category) {
    currentCategory.value = category
    page.value = 1
    await fetchEmails({
      page: 1,
      page_size: pageSize.value,
      category: currentCategory.value !== 'All' ? currentCategory.value : undefined,
      priority: currentPriority.value || undefined,
      is_read: currentUnread.value === true ? false : undefined,
    })
  }

  async function setPriority(priority) {
    currentPriority.value = priority
    page.value = 1
    await fetchEmails({
      page: 1,
      page_size: pageSize.value,
      category: currentCategory.value !== 'All' ? currentCategory.value : undefined,
      priority: currentPriority.value || undefined,
      is_read: currentUnread.value === true ? false : undefined,
    })
  }

  async function setUnreadOnly(unreadOnly = true) {
    // unreadOnly: true -> show only unread (is_read=false on server)
    currentUnread.value = unreadOnly ? true : null
    page.value = 1
    await fetchEmails({
      page: 1,
      page_size: pageSize.value,
      category: currentCategory.value !== 'All' ? currentCategory.value : undefined,
      priority: currentPriority.value || undefined,
      is_read: currentUnread.value === true ? false : undefined,
    })
  }

  return {
    emails,
    selectedEmail,
    categories,
    loading,
    error,
    currentCategory,
    currentPriority,
    page,
    pageSize,
    hasMore,
    totalCount,
    unreadCount,
    filteredEmails,
    fetchEmails,
    fetchEmailStats,
    fetchEmailDetail,
    syncEmails,
    fetchCategories,
    setCategory,
    setPriority,
    markRead,
    goToPage,
    nextPage,
    prevPage,
    currentUnread,
    setUnreadOnly,
  }
})
