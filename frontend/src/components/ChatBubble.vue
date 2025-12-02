<template>
  <div>
    <!-- 半透明背景遮罩 -->
    <Transition name="fade">
      <div v-if="chatStore.isOpen" class="chat-backdrop fixed inset-0 z-40 backdrop-blur-sm" @click="chatStore.closeChat"></div>
    </Transition>

    <!-- 聊天面板 -->
    <div class="fixed bottom-6 right-6 z-50 flex flex-col items-end gap-4">
      <Transition name="slide-up">
        <div
          v-if="chatStore.isOpen"
          class="flex h-[min(75vh,600px)] w-[min(440px,calc(100vw-3rem))] flex-col overflow-hidden rounded-2xl border border-app-subtle bg-app-card shadow-2xl"
        >
          <!-- 聊天头部 -->
          <header class="flex shrink-0 items-center justify-between bg-brand-gradient px-5 py-4 text-white">
            <div class="flex items-center gap-3">
              <div class="grid h-10 w-10 place-items-center rounded-full bg-white/20 text-lg backdrop-blur" aria-hidden="true">
                🤖
              </div>
              <div>
                <p class="text-base font-semibold">Assistant</p>
                <p class="text-xs opacity-90">Planner · RAG · Outlook</p>
              </div>
            </div>
            <button
              type="button"
              class="grid h-9 w-9 place-items-center rounded-full transition hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/50"
              aria-label="Close assistant dialog"
              @click="chatStore.closeChat"
            >
              ✕
            </button>
          </header>

          <!-- 消息列表 -->
          <section ref="messagesRef" class="flex-1 space-y-4 overflow-y-auto bg-app-surface px-5 py-4">
            <!-- 欢迎提示 -->
            <div v-if="!chatStore.messages.length && !chatStore.loading" class="rounded-xl border border-app-subtle bg-app-card p-4">
              <p class="mb-3 text-sm font-medium text-app-strong">👋 Try these:</p>
              <div class="space-y-2">
                <button class="quick-action" type="button" @click="quick('Do I have course assignment DDLs this week?')">
                  📅 Do I have any course assignment DDLs this week?
                </button>
                <button class="quick-action" type="button" @click="quick('Start profile initialization')">
                  ✨ Start profile initialization
                </button>
                <button class="quick-action" type="button" @click="quick('Summarize my recent academic emails')">
                  📚 Summarize my recent academic emails
                </button>
              </div>
            </div>

            <!-- 消息气泡 -->
            <article
              v-for="(message, index) in chatStore.messages"
              :key="index"
              :class="['flex gap-3', message.role === 'user' ? 'justify-end' : 'justify-start']"
            >
              <!-- 助手头像 -->
              <div v-if="message.role !== 'user'" class="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-linear-to-br from-blue-500 to-purple-500 text-sm font-bold text-white shadow-sm">
                AI
              </div>

              <!-- 消息内容 -->
              <div
                :class="[
                  'message-bubble max-w-[75%] rounded-2xl px-4 py-3 text-sm shadow-sm',
                  message.role === 'user'
                    ? 'bg-brand-gradient text-white'
                    : message.role === 'error'
                      ? 'border border-red-300 bg-red-50 text-red-700 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-200'
                      : 'border border-app-subtle bg-app-card text-app-body',
                ]"
              >
                <p class="whitespace-pre-wrap leading-relaxed">{{ message.content }}</p>

                <!-- 工具调用详情 -->
                <div v-if="message.data?.type === 'tool_execution'" class="mt-3 space-y-2 rounded-xl border border-app-subtle bg-app-surface/50 p-3 text-xs">
                  <p class="font-semibold text-app-strong">🔧 Tool calls</p>
                  <ul class="space-y-1.5">
                    <li v-for="(tr, i) in message.data.tool_results" :key="i" class="flex items-center justify-between gap-2">
                      <span class="truncate font-mono text-[11px]" :title="tr.function_name">{{ tr.function_name }}</span>
                      <span :class="tr.success ? 'text-emerald-500' : 'text-red-500'">{{ tr.success ? '✓' : '✗' }}</span>
                    </li>
                  </ul>
                  <pre v-if="tracesSnippet(message.data)" class="mt-2 max-h-32 overflow-y-auto rounded-lg bg-slate-900 px-3 py-2 text-[10px] leading-relaxed text-slate-100 dark:bg-slate-800">{{ tracesSnippet(message.data) }}</pre>
                </div>
              </div>

              <!-- 用户头像 -->
              <div v-if="message.role === 'user'" class="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-app-muted text-sm font-semibold text-app-strong">
                Me
              </div>
            </article>

            <!-- 加载动画 -->
            <div v-if="chatStore.loading" class="flex items-center gap-2 text-sm text-app-muted">
              <span class="loading-dots" aria-hidden="true"></span>
              <span>AI is thinking...</span>
            </div>
          </section>

          <!-- 输入区域 -->
          <footer class="shrink-0 border-t border-app-subtle bg-app-card px-4 py-4">
            <form @submit.prevent="sendMessage" class="flex items-end gap-2">
              <textarea
                v-model="inputMessage"
                ref="textareaRef"
                placeholder="Type a message (Enter to send, Shift+Enter for newline)"
                rows="1"
                @keydown.enter.exact.prevent="inputMessage.trim() && !chatStore.loading ? sendMessage() : null"
                @keydown.enter.shift.stop
                class="max-h-32 min-h-10 flex-1 resize-none rounded-xl border border-app-subtle bg-app-surface px-4 py-2.5 text-sm text-app-body placeholder-app-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 disabled:opacity-60"
                :disabled="chatStore.loading"
              ></textarea>
              <button
                type="submit"
                class="btn-primary h-10 px-5"
                :disabled="!inputMessage.trim() || chatStore.loading"
              >
                Send
              </button>
            </form>
          </footer>
        </div>
      </Transition>

      <!-- 打开按钮 -->
      <button
        type="button"
        class="grid h-14 w-14 place-items-center rounded-full bg-brand-gradient text-2xl text-white shadow-lg transition hover:scale-105 hover:shadow-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 focus-visible:ring-offset-2"
        :class="{ 'animate-pulse': hasUnread }"
        :aria-label="chatStore.isOpen ? 'Close assistant dialog' : 'Open assistant dialog'"
        @click="chatStore.toggleChat"
      >
        💬
      </button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue'
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()
const inputMessage = ref('')
const messagesRef = ref(null)
const textareaRef = ref(null)

const hasUnread = computed(() => !chatStore.isOpen && chatStore.messages.length > 0)

watch(
  () => chatStore.messages.length,
  async () => {
    await nextTick()
    if (messagesRef.value) {
      messagesRef.value.scrollTop = messagesRef.value.scrollHeight
    }
  }
)

watch(
  () => chatStore.isOpen,
  (open) => {
    if (open) {
      nextTick(() => textareaRef.value?.focus())
    }
  }
)

async function sendMessage() {
  if (!inputMessage.value.trim()) return

  const message = inputMessage.value
  inputMessage.value = ''

  await chatStore.sendMessage(message)
}

function quick(text) {
  inputMessage.value = ''
  chatStore.sendMessage(text)
}

function tracesSnippet(data) {
  if (!data?.tool_results) return ''
  const first = data.tool_results.find((item) => item?.raw)
  if (!first) return ''
  return typeof first.raw === 'string' ? first.raw.slice(0, 500) : JSON.stringify(first.raw, null, 2)
}
</script>

<style scoped>
.slide-up-enter-active,
.slide-up-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.slide-up-enter-from,
.slide-up-leave-to {
  opacity: 0;
  transform: translateY(20px) scale(0.95);
}

.quick-action {
  width: 100%;
  border-radius: 0.5rem;
  border: 1px solid var(--color-app-subtle);
  background-color: var(--color-app-surface);
  padding: 0.5rem 0.75rem;
  text-align: left;
  font-size: 0.75rem;
  color: var(--color-app-muted);
  transition: all 0.2s;
}

.quick-action:hover {
  border-color: rgb(96, 165, 250);
  background-color: rgb(239, 246, 255);
  color: rgb(37, 99, 235);
}

html.dark .quick-action:hover {
  background-color: rgba(59, 130, 246, 0.1);
}

.loading-dots::before {
  content: '●●●';
  display: inline-block;
  animation: loading-dots 1.4s infinite;
}

@keyframes loading-dots {

  0%,
  20% {
    opacity: 0.2;
  }

  50% {
    opacity: 1;
  }

  100% {
    opacity: 0.2;
  }
}

.message-bubble {
  animation: slide-in 0.3s ease-out;
}

@keyframes slide-in {
  from {
    opacity: 0;
    transform: translateY(10px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>

