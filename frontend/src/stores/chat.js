import { defineStore } from 'pinia'
import { ref } from 'vue'
import { apiClient } from '@/api/client'

export const useChatStore = defineStore('chat', () => {
  const messages = ref([])
  const isOpen = ref(false)
  const loading = ref(false)

  function toggleChat() {
    isOpen.value = !isOpen.value
  }

  function openChat() {
    isOpen.value = true
  }

  function closeChat() {
    isOpen.value = false
  }

  async function sendMessage(message) {
    // Add user message
    messages.value.push({
      role: 'user',
      content: message,
      timestamp: new Date(),
    })

    loading.value = true
    try {
      // Build history for API
      const history = messages.value
        .slice(0, -1)
        .map((m) => ({ role: m.role, content: m.content }))

      const response = await apiClient.chat(message, history)

      // Add assistant response
      messages.value.push({
        role: 'assistant',
        content: response.content || JSON.stringify(response, null, 2),
        data: response,
        timestamp: new Date(),
      })
    } catch (error) {
      messages.value.push({
        role: 'error',
        content: `Error: ${error.message}`,
        timestamp: new Date(),
      })
    } finally {
      loading.value = false
    }
  }

  function clearMessages() {
    messages.value = []
  }

  return {
    messages,
    isOpen,
    loading,
    toggleChat,
    openChat,
    closeChat,
    sendMessage,
    clearMessages,
  }
})
