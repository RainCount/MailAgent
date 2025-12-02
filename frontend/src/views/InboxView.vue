<template>
  <!-- 桌面应用风格的全屏布局 -->
  <div class="inbox-view flex h-screen flex-col overflow-hidden bg-app-surface text-app-body">
    <!-- 顶部工具栏 -->
    <header class="flex h-16 shrink-0 items-center justify-between border-b border-app-subtle bg-app-card px-6 shadow-sm">
      <div class="flex items-center gap-4">
        <!-- 应用Logo -->
        <div class="flex items-center gap-3">
          <div class="grid h-9 w-9 place-items-center rounded-lg bg-brand-gradient text-sm font-bold text-white shadow-sm">
            MA
          </div>
          <div>
            <h1 class="text-lg font-semibold leading-tight text-app-strong">Mail Agent</h1>
            <p class="text-[11px] text-app-muted">Multi-Agent RAG System</p>
          </div>
        </div>
      </div>

      <!-- 顶部操作栏 -->
      <div class="flex items-center gap-3">
        <!-- 同步按钮 -->
        <button
          type="button"
          class="btn-secondary"
          :disabled="emailStore.loading"
          @click="syncEmails"
          title="Sync incremental emails"
        >
          <span class="text-base" aria-hidden="true">↻</span>
          <span class="hidden sm:inline">{{ emailStore.loading ? 'Syncing' : 'Sync' }}</span>
        </button>

        <!-- 强制同步 -->
        <button
          type="button"
          class="btn-ghost"
          :disabled="emailStore.loading"
          @click="forceSync"
          title="Force full sync"
        >
          <span class="text-base" aria-hidden="true">⚡</span>
          <span class="hidden sm:inline">Force</span>
        </button>

        <!-- 主题切换 -->
        <button
          type="button"
          class="btn-icon"
          aria-label="Toggle theme"
          @click="handleThemeToggle"
        >
          <span v-if="isDark" class="text-base">☀️</span>
          <span v-else class="text-base">🌙</span>
        </button>

        <!-- 退出 -->
        <button
          v-if="auth.loggedIn"
          type="button"
          class="btn-ghost"
          @click="logout"
        >
          <span aria-hidden="true">⇦</span>
          <span class="hidden sm:inline">Sign out</span>
        </button>
      </div>
    </header>

    <!-- 主内容区:三栏布局 -->
    <div class="flex flex-1 overflow-hidden">
      <!-- 左侧边栏:导航和筛选 -->
      <aside class="hidden w-64 shrink-0 flex-col border-r border-app-subtle bg-app-card lg:flex">
        <div class="flex-1 space-y-6 overflow-y-auto px-4 py-6">
          <FiltersPanel
            :display-tabs="displayTabs"
            :current-category="emailStore.currentCategory"
            :set-category="emailStore.setCategory"
            :priorities="priorities"
            :current-priority="emailStore.currentPriority"
            :set-priority="setPriority"
            :current-unread="emailStore.currentUnread"
            :set-unread="emailStore.setUnreadOnly"
          />
        </div>

        <!-- Agent日志(侧边栏底部) -->
        <div v-if="syncEvents.length" class="border-t border-app-subtle p-4">
          <div class="mb-3 flex items-center justify-between">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-app-muted">Execution log</h3>
            <button
              type="button"
              class="text-xs text-app-muted hover:text-app-strong"
              @click="logsCollapsed = !logsCollapsed"
            >
              {{ logsCollapsed ? '▼' : '▲' }}
            </button>
          </div>
          <Transition name="fade">
            <div v-if="!logsCollapsed" class="max-h-48 space-y-2 overflow-y-auto text-[11px]">
              <div v-for="(e, i) in syncEvents.slice(-5)" :key="i" class="rounded-lg bg-app-surface p-2">
                <p class="font-medium text-app-strong">{{ e.message }}</p>
                <p v-if="e.summary" class="mt-1 text-app-muted">
                  Updated:{{ e.summary.updated }} Errors:{{ e.summary.errors }}
                </p>
              </div>
            </div>
          </Transition>
        </div>
      </aside>

      <!-- 中间栏:邮件列表 -->
      <section class="flex w-full flex-col border-r border-app-subtle bg-app-surface lg:w-96">
        <!-- 列表头部 -->
        <div class="shrink-0 border-b border-app-subtle bg-app-card px-4 py-3">
          <div class="flex items-center justify-between">
            <h2 class="text-sm font-semibold text-app-strong">Inbox</h2>
            <span class="text-xs text-app-muted">Total: {{ emailStore.totalCount }} / Unread: {{ emailStore.unreadCount }}</span>
          </div>
          <!-- 移动端筛选切换 -->
            <button
            class="mt-2 flex w-full items-center justify-between rounded-lg border border-app-subtle bg-app-surface px-3 py-2 text-sm text-app-muted transition hover:bg-app-muted/30 lg:hidden"
            type="button"
            @click="filtersExpanded = !filtersExpanded"
          >
            <span>Filters</span>
            <span>{{ filtersExpanded ? '▲' : '▼' }}</span>
          </button>
        </div>

        <!-- 移动端筛选面板 -->
        <Transition name="slide-down">
          <div v-if="filtersExpanded" class="border-b border-app-subtle bg-app-card p-4 lg:hidden">
            <FiltersPanel
              :display-tabs="displayTabs"
              :current-category="emailStore.currentCategory"
              :set-category="emailStore.setCategory"
              :priorities="priorities"
              :current-priority="emailStore.currentPriority"
              :set-priority="setPriority"
              :current-unread="emailStore.currentUnread"
              :set-unread="emailStore.setUnreadOnly"
            />
          </div>
        </Transition>

        <!-- 加载进度条 -->
        <div v-if="emailStore.loading" class="h-0.5 w-full overflow-hidden bg-app-subtle">
          <div class="h-full w-1/3 bg-brand-gradient animate-[loading-bar_1.4s_ease-in-out_infinite]"></div>
        </div>

        <!-- 错误提示 -->
        <div v-if="emailStore.error" class="mx-4 my-3 rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-500/40 dark:bg-red-500/15" role="alert">
          <p class="font-medium">{{ emailStore.error }}</p>
          <button class="mt-1 text-red-600 underline" type="button" @click="syncEmails">重试</button>
        </div>

        <!-- 邮件列表 -->
        <div class="flex-1 overflow-y-auto">
          <!-- 加载骨架 -->
          <div v-if="emailStore.loading && !emailStore.emails.length" class="space-y-px">
            <div v-for="n in 8" :key="n" class="skeleton-card h-24"></div>
          </div>

          <!-- 空状态 -->
          <div v-else-if="!emailStore.emails.length" class="flex h-full flex-col items-center justify-center p-8 text-center">
            <div class="mb-4 text-5xl opacity-40">📭</div>
            <h3 class="text-base font-semibold text-app-strong">No emails</h3>
            <p class="mt-1 text-sm text-app-muted">Try syncing to fetch the latest emails</p>
            <button
              class="mt-4 btn-primary"
              type="button"
              @click="syncEmails"
            >
              <span aria-hidden="true">↻</span>
              <span>Sync now</span>
            </button>
          </div>

          <!-- 邮件卡片 -->
          <div v-else class="divide-y divide-app-subtle">
            <EmailCard
              v-for="email in emailStore.emails"
              :key="email.id"
              :email="email"
              :active="selectedEmailId === email.id"
              @click="viewEmail(email)"
            />
          </div>
        </div>

        <!-- 分页 -->
        <div v-if="emailStore.emails.length" class="flex shrink-0 items-center justify-center gap-2 border-t border-app-subtle bg-app-card px-4 py-3">
          <button
            type="button"
            class="btn-icon-sm"
            :disabled="emailStore.page <= 1 || emailStore.loading"
            @click="emailStore.prevPage()"
            aria-label="Previous page"
          >
            ‹
          </button>
          <span class="text-xs text-app-muted">Page {{ emailStore.page }}</span>
          <button
            type="button"
            class="btn-icon-sm"
            :disabled="!emailStore.hasMore || emailStore.loading"
            @click="emailStore.nextPage()"
            aria-label="Next page"
          >
            ›
          </button>
        </div>
      </section>

      <!-- 右侧:完整邮件详情面板 -->
      <div class="hidden flex-1 flex-col overflow-hidden bg-app-surface lg:flex">
        <div v-if="!selectedEmailId" class="flex h-full flex-col items-center justify-center text-center">
          <div class="mb-6 text-6xl opacity-20">📧</div>
          <h3 class="text-lg font-semibold text-app-strong">Select an email</h3>
          <p class="mt-2 text-sm text-app-muted">Click an email to view its details and AI analysis</p>
        </div>

        <div v-else-if="previewLoading" class="flex h-full flex-col items-center justify-center p-6">
          <!-- 预览加载骨架 -->
          <div class="w-full max-w-4xl space-y-4">
            <!-- 头部骨架 -->
            <div class="skeleton-card h-20 px-4 py-3">
              <div class="flex items-center justify-between h-full">
                <div class="flex-1 space-y-3">
                  <div class="skeleton-line w-1/2"></div>
                  <div class="skeleton-line w-1/4"></div>
                </div>
                <div class="w-24">
                  <div class="skeleton-line w-16"></div>
                </div>
              </div>
            </div>

            <!-- 内容骨架: 左正文 (大) + 右侧栏 (小) -->
            <div class="grid gap-4 md:grid-cols-3">
              <div class="md:col-span-2">
                <div class="skeleton-card h-80 p-4">
                  <div class="space-y-3">
                    <div class="skeleton-line w-3/4"></div>
                    <div class="skeleton-line w-full"></div>
                    <div class="skeleton-line w-full"></div>
                    <div class="skeleton-line w-5/6"></div>
                    <div class="skeleton-line w-2/3"></div>
                  </div>
                </div>
              </div>
              <aside>
                <div class="skeleton-card mb-4 h-28 p-4"></div>
                <div class="skeleton-card mb-4 h-32 p-4"></div>
                <div class="skeleton-card h-20 p-4"></div>
              </aside>
            </div>
          </div>
        </div>

        <div v-else-if="previewEmail" class="flex h-full flex-col">
          <!-- 邮件头部 -->
          <div class="shrink-0 border-b border-app-subtle bg-app-card px-6 py-4">
            <div class="flex items-start justify-between gap-4">
              <div class="min-w-0 flex-1 space-y-2">
                <div class="flex flex-wrap items-center gap-2">
                  <h2 class="text-xl font-bold text-app-strong">{{ previewEmail.subject || '(无主题)' }}</h2>
                  <span v-if="previewEmail.flag?.flagStatus === 'flagged'" class="inline-flex items-center rounded-full border border-red-200 bg-red-500/10 px-2 py-1 text-xs font-semibold text-red-600">
                    🚩 已标记
                  </span>
                  <span v-if="previewEmail.importance === 'high'" class="badge badge-high px-2 py-1 text-[11px]">
                    HIGH
                  </span>
                  <span v-if="aiMeta?.priority" :class="['badge text-xs font-semibold', priorityBadgeClass(aiMeta.priority)]">
                    AI {{ aiMeta.priority }}
                  </span>
                </div>
                <p class="text-sm text-app-muted">
                  来自:{{ previewEmail.from?.emailAddress?.name || previewEmail.from?.emailAddress?.address }} · {{ formatDate(previewEmail.receivedDateTime) }}
                </p>
              </div>
              
              <!-- 操作菜单 -->
              <div class="relative" ref="previewActionsRef">
                <button
                  type="button"
                  class="btn-icon"
                  @click="previewActionsOpen = !previewActionsOpen"
                  title="Actions"
                >
                  <span class="text-base">⋮</span>
                </button>
                <Transition name="fade">
                  <div
                    v-if="previewActionsOpen"
                    class="absolute right-0 top-full z-10 mt-2 w-48 rounded-xl border border-app-subtle bg-app-card p-2 shadow-soft"
                  >
                    <button
                      type="button"
                      class="w-full rounded-lg px-3 py-2 text-left text-sm text-app-muted transition hover:bg-app-muted/50 hover:text-app-strong"
                      @click="handlePreviewAction('reclassify')"
                    >
                      Reclassify
                    </button>
                    <button
                      type="button"
                      class="w-full rounded-lg px-3 py-2 text-left text-sm text-app-muted transition hover:bg-app-muted/50 hover:text-app-strong"
                      @click="handlePreviewAction('force')"
                    >
                      Force re-ingest + classify
                    </button>
                  </div>
                </Transition>
              </div>
            </div>

            <!-- 分类标签 -->
            <div v-if="previewEmail.categories?.length" class="mt-3 flex flex-wrap gap-2">
              <span
                v-for="c in previewEmail.categories"
                :key="c"
                :class="['inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold border transition-colors', categoryBadgeClass(c)]"
              >
                {{ c }}
              </span>
            </div>
          </div>

          <!-- 加载进度条 -->
          <div v-if="aiAnalysisLoading" class="h-0.5 w-full overflow-hidden bg-app-subtle">
            <div class="h-full w-1/3 bg-brand-gradient animate-[loading-bar_1.4s_ease-in-out_infinite]"></div>
          </div>

          <!-- 反馈消息 -->
          <Transition name="fade">
            <div
              v-if="fbMessage"
              class="mx-4 mt-3 flex items-center gap-3 rounded-xl border border-app-subtle bg-app-card px-4 py-2 shadow-sm"
              role="status"
              aria-live="polite"
            >
              <span aria-hidden="true">{{ fbStatus === 'success' ? '✅' : '⚠️' }}</span>
              <span class="text-sm text-app-strong">{{ fbMessage }}</span>
            </div>
          </Transition>

          <!-- 内容区域 (不滚动) -->
          <div class="flex-1 overflow-hidden">
            <div class="grid h-full gap-4 p-4 md:grid-cols-3">
              <!-- 左侧:邮件正文 (占 2/3) -->
              <article class="md:col-span-2 flex flex-col overflow-hidden rounded-2xl border border-app-subtle bg-app-card shadow-sm">
                <header class="flex shrink-0 items-center justify-between border-b border-app-subtle px-4 py-3">
                  <h3 class="text-sm font-semibold text-app-strong">Email body</h3>
                  <span class="text-xs text-app-muted">HTML processed</span>
                </header>
                <div class="flex-1 overflow-y-auto px-4 py-4 text-sm leading-7 text-app-body">
                  <!-- 将 HTML 正文包在自定义容器中，避免 typography 的 max-width 限制，并对邮件常见结构做适配 -->
                  <div v-if="previewHasHtml" class="email-html w-full" v-html="previewSanitizedHtml"></div>
                  <div v-else class="whitespace-pre-wrap">{{ previewBodyText }}</div>
                </div>
              </article>

              <!-- 右侧:智能分析和反馈 (占 1/3) -->
              <aside class="flex flex-col gap-4 overflow-y-auto">
                <!-- AI 智能标注 (默认展开) -->
                <section class="shrink-0 rounded-2xl border border-app-subtle bg-app-card p-4 shadow-sm">
                  <header class="flex items-center justify-between">
                    <h3 class="text-sm font-semibold text-app-strong">AI annotations</h3>
                      <button
                      v-if="aiMeta?.reason"
                      type="button"
                      class="text-xs text-app-muted transition hover:text-app-strong"
                      @click="reasonExpanded = !reasonExpanded"
                    >
                          {{ reasonExpanded ? 'Collapse' : 'Reason' }}
                    </button>
                  </header>
                  <div v-if="aiMeta" class="mt-3 space-y-3 text-sm text-app-body">
                    <div class="flex flex-wrap items-center gap-2">
                      <span class="text-xs text-app-muted">Priority</span>
                      <span :class="['badge text-xs font-semibold', priorityBadgeClass(aiMeta.priority)]">
                        {{ aiMeta.priority || 'Medium' }}
                      </span>
                      <span v-if="aiMeta.need_reply" class="badge badge-medium text-xs">Need reply</span>
                    </div>
                    <Transition name="fade">
                      <p v-if="aiMeta.reason && reasonExpanded" class="rounded-xl bg-app-muted/40 p-3 text-xs text-app-muted">
                        {{ aiMeta.reason }}
                      </p>
                    </Transition>
                    <div v-if="aiMeta.recommended_actions?.length" class="space-y-2">
                      <span class="text-xs text-app-muted">Recommended actions</span>
                      <div class="flex flex-wrap gap-2">
                        <button
                          v-for="a in aiMeta.recommended_actions"
                          :key="a"
                          type="button"
                          class="chip text-xs"
                        >
                          <span aria-hidden="true">⚡</span>
                          <span>{{ a }}</span>
                        </button>
                      </div>
                    </div>
                  </div>
                  <p v-else class="mt-3 text-sm text-app-muted">No AI annotations</p>
                </section>

                <!-- 原始信息 -->
                <section class="shrink-0 rounded-2xl border border-app-subtle bg-app-card p-4 shadow-sm">
                  <h3 class="text-sm font-semibold text-app-strong">Raw info</h3>
                  <dl class="mt-3 grid gap-2 text-xs text-app-muted">
                    <div class="flex flex-col gap-1">
                      <dt class="uppercase tracking-wide text-[10px] text-app-muted/70">From</dt>
                      <dd class="truncate text-app-body">{{ previewEmail.from?.emailAddress?.address }}</dd>
                    </div>
                    <div v-if="previewToRecipients" class="flex flex-col gap-1">
                      <dt class="uppercase tracking-wide text-[10px] text-app-muted/70">To</dt>
                      <dd class="truncate text-app-body">{{ previewToRecipients }}</dd>
                    </div>
                    <div class="flex justify-between">
                      <dt class="text-app-muted">Importance</dt>
                      <dd class="text-app-body">{{ previewEmail.importance || 'normal' }}</dd>
                    </div>
                    <div class="flex justify-between">
                      <dt class="text-app-muted">Attachments</dt>
                      <dd class="text-app-body">{{ previewEmail.hasAttachments ? 'Yes' : 'No' }}</dd>
                    </div>
                  </dl>
                </section>

                <!-- 手动反馈 (默认折叠) -->
                <section class="shrink-0 rounded-2xl border border-app-subtle bg-app-card p-4 shadow-sm">
                  <div class="flex items-center justify-between">
                    <h3 class="text-sm font-semibold text-app-strong">Manual feedback</h3>
                    <button
                      type="button"
                      class="text-xs text-app-muted transition hover:text-app-strong"
                      @click="feedbackExpanded = !feedbackExpanded"
                    >
                      {{ feedbackExpanded ? 'Collapse' : 'Expand' }}
                    </button>
                  </div>
                  <Transition name="fade">
                    <div v-if="feedbackExpanded" class="mt-3 space-y-3 text-sm">
                      <div>
                        <div class="text-xs text-app-muted">Category</div>
                        <div class="mt-2 flex flex-wrap gap-2">
                          <label v-for="c in categoryOptions" :key="c" class="inline-flex items-center gap-1.5 rounded-full border border-app-subtle bg-app-muted/30 px-2.5 py-1 text-xs text-app-muted transition hover:border-transparent hover:bg-app-muted/60 hover:text-app-strong">
                            <input type="checkbox" :value="c" v-model="fbCategories" class="h-3 w-3 rounded border-app-subtle text-blue-600" />
                            <span>{{ c }}</span>
                          </label>
                        </div>
                      </div>
                      <div>
                        <label class="text-xs text-app-muted" for="fbPriority">Priority</label>
                        <select id="fbPriority" v-model="fbPriority" class="mt-1.5 w-full rounded-lg border border-app-subtle bg-app-surface px-3 py-2 text-sm text-app-body focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400">
                          <option value="High">High</option>
                          <option value="Medium">Medium</option>
                          <option value="Low">Low</option>
                          <option value="Uninteresting">Uninteresting</option>
                        </select>
                      </div>
                        <label class="inline-flex items-center gap-2 text-xs text-app-muted">
                        <input type="checkbox" v-model="fbNeedReply" class="h-3 w-3 rounded border-app-subtle text-blue-600" />
                        <span>Need reply</span>
                      </label>
                      <div>
                        <label class="text-xs text-app-muted" for="likeTopics">喜欢的主题</label>
                        <input
                          id="likeTopics"
                          v-model="fbLikeTopicsText"
                          placeholder="e.g., Academic, Course"
                          class="mt-1.5 w-full rounded-lg border border-app-subtle bg-app-surface px-3 py-2 text-sm text-app-body focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
                        />
                      </div>
                      <div>
                        <label class="text-xs text-app-muted" for="dislikeTopics">不喜欢的主题</label>
                        <input
                          id="dislikeTopics"
                          v-model="fbDislikeTopicsText"
                          placeholder="e.g., Promotion"
                          class="mt-1.5 w-full rounded-lg border border-app-subtle bg-app-surface px-3 py-2 text-sm text-app-body focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
                        />
                      </div>
                      <div>
                        <label class="text-xs text-app-muted" for="fbNote">备注</label>
                        <textarea
                          id="fbNote"
                          v-model="fbNote"
                          rows="2"
                          placeholder="Optional"
                          class="mt-1.5 w-full rounded-lg border border-app-subtle bg-app-surface px-3 py-2 text-sm text-app-body focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
                        ></textarea>
                      </div>
                      <div class="flex items-center gap-2">
                        <button
                          type="button"
                          class="flex-1 inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-60"
                          :disabled="fbSaving"
                          @click="submitFeedback"
                        >
                          <span v-if="fbSaving" class="inline-flex h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent"></span>
                          <span>{{ fbSaving ? 'Submitting' : 'Submit' }}</span>
                        </button>
                        <button
                          type="button"
                          class="text-xs text-app-muted underline-offset-4 transition hover:text-app-strong hover:underline"
                          @click="resetFeedback"
                        >
                          Reset
                        </button>
                      </div>
                    </div>
                  </Transition>
                </section>
              </aside>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 聊天气泡 -->
    <ChatBubble />
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, computed, ref, inject, watch } from 'vue'
import { useEmailStore } from '@/stores/email'
import { useAuthStore } from '@/stores/auth'
import EmailCard from '@/components/EmailCard.vue'
import ChatBubble from '@/components/ChatBubble.vue'
import { apiClient } from '@/api/client'
import { useRouter } from 'vue-router'
import { useChatStore } from '@/stores/chat'
import FiltersPanel from '@/components/FiltersPanel.vue'
import DOMPurify from 'dompurify'

const emailStore = useEmailStore()
const auth = useAuthStore()
const router = useRouter()
const chatStore = useChatStore()

// Default tabs shown in the left sidebar
const defaultTabs = ['All', 'Academic', 'Course', 'Administrative', 'Association', 'Promotion', 'Task', 'Notification', 'Lecture', 'Event']
// Priorities now include a conservative option 'Uninteresting' used for mass sends/ads unrelated to the user
const priorities = ['High', 'Medium', 'Low', 'Uninteresting']

const displayTabs = computed(() => {
  const names = emailStore.categories?.map((c) => c.displayName || c.name).filter(Boolean) || []
  const base = defaultTabs.filter((t) => t !== 'All')
  const merged = Array.from(new Set([...base, ...names]))
  return ['All', ...merged]
})

// UI状态
const syncEvents = ref([])
const filtersExpanded = ref(false)
const logsCollapsed = ref(false)
const selectedEmailId = ref(null)
const previewEmail = ref(null)
const aiMeta = ref(null)
const aiAnalysisLoading = ref(false)
const previewLoading = ref(false)
const previewActionsOpen = ref(false)
const previewActionsRef = ref(null)
const reasonExpanded = ref(true)
const feedbackExpanded = ref(false)

// 反馈表单状态
const fbCategories = ref([])
// Default feedback priority is set to the more conservative 'Uninteresting' to encourage users to explicitly mark important emails as High
const fbPriority = ref('Uninteresting')
const fbNeedReply = ref(false)
const fbLikeTopicsText = ref('')
const fbDislikeTopicsText = ref('')
const fbNote = ref('')
const fbSaving = ref(false)
const fbMessage = ref('')
const fbStatus = ref(null)

const themeContext = inject('themeMode', null)
const theme = themeContext?.theme || ref('light')
const isDark = computed(() => theme.value === 'dark')

// 预览邮件的HTML处理
const previewContentType = computed(() => previewEmail.value?.body?.contentType?.toLowerCase?.() || '')
const previewHasHtml = computed(() => previewContentType.value === 'html' && !!previewEmail.value?.body?.content)
const previewSanitizedHtml = computed(() => (previewHasHtml.value ? DOMPurify.sanitize(previewEmail.value.body.content) : ''))
const previewBodyText = computed(() => {
  if (previewContentType.value === 'text') return previewEmail.value?.body?.content || ''
  return previewEmail.value?.bodyPreview || ''
})

// 收件人列表
const previewToRecipients = computed(() =>
  (previewEmail.value?.toRecipients || [])
    .map(r => r.emailAddress?.address)
    .filter(Boolean)
    .join(', ')
)

// 分类选项
const categoryOptions = computed(() => {
  const names = emailStore.categories?.map((c) => c.displayName || c.name).filter(Boolean) || []
  const fromEmail = previewEmail.value?.categories || []
  return Array.from(new Set([...names, ...fromEmail]))
})

// Watch for selected email change and update feedback form
watch(previewEmail, (val) => {
  if (!val) return
  fbCategories.value = [...(val.categories || [])]
  fbPriority.value = aiMeta.value?.priority || 'Uninteresting'
  fbNeedReply.value = !!aiMeta.value?.need_reply
}, { immediate: true })

// 监听选中的邮件,加载详情
watch(selectedEmailId, async (id) => {
  if (!id) {
    previewEmail.value = null
    aiMeta.value = null
    return
  }
  try {
    previewLoading.value = true
    previewEmail.value = await apiClient.getEmail(id)
    // Mark as read
    if (previewEmail.value?.isRead === false) {
      await apiClient.markEmailRead(id, true).catch(() => { })
      emailStore.markRead(id, true)
    }
    // 提取 AI 元数据
    loadAIMetadata()
  } catch (e) {
    console.error('Load preview failed:', e)
  }
  finally {
    previewLoading.value = false
  }
})

// Click outside to close the actions menu
function handleClickOutside(event) {
  if (previewActionsRef.value && !previewActionsRef.value.contains(event.target)) {
    previewActionsOpen.value = false
  }
}

onMounted(async () => {
  document.addEventListener('click', handleClickOutside)
  await emailStore.fetchCategories()
  await emailStore.fetchEmails()
  // If first login has no messages, automatically trigger a delta sync (initial full sync included)
  if (!emailStore.emails || emailStore.emails.length === 0) {
    try {
      const res = await emailStore.syncEmails()
      syncEvents.value = res?.events || []
    } catch {
      // ignore auto sync failure; user can manually click 'Sync'
    }
  }
  // 画像状态检查：移至 profileStore 并仅在首次会话检查，避免每次返回都触发请求
  try {
    const { useProfileStore } = await import('@/stores/profile')
    const profileStore = useProfileStore()
    const firstCheck = await profileStore.ensureChecked()
    if (firstCheck && profileStore.initialized === false) {
      chatStore.openChat()
      await chatStore.sendMessage('Hi, this is my first time here—please help me create my preference profile.')
    }
  } catch {
    // ignore
  }
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
})

async function syncEmails() {
  try {
    const res = await emailStore.syncEmails()
    syncEvents.value = res?.events || []
    logsCollapsed.value = false
  } catch (error) {
    console.error('Sync failed:', error)
  }
}

async function forceSync() {
  try {
    const res = await emailStore.syncEmails({ force: true })
    syncEvents.value = res?.events || []
  } catch (error) {
    console.error('Force sync failed:', error)
  }
}

function viewEmail(email) {
  // 桌面布局:更新预览面板
  // 移动端:直接跳转详情页
  if (window.innerWidth >= 1024) {
    selectedEmailId.value = email.id
  } else {
    router.push({ name: 'email-detail', params: { id: email.id } })
  }
}

async function logout() {
  await auth.logout()
  window.location.href = '/login'
}

function setPriority(priority) {
  emailStore.setPriority(priority === emailStore.currentPriority ? null : priority)
}

function handleThemeToggle() {
  if (themeContext?.toggleTheme) {
    themeContext.toggleTheme()
  }
}

function formatDate(dateString) {
  if (!dateString) return ''
  const date = new Date(dateString)
  const now = new Date()
  const diffMs = now - date
  const diffMins = Math.floor(diffMs / 60000)
  const diffHours = Math.floor(diffMs / 3600000)
  const diffDays = Math.floor(diffMs / 86400000)

  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins} minutes ago`
  if (diffHours < 24) return `${diffHours} hours ago`
  if (diffDays < 7) return `${diffDays} days ago`
  return date.toLocaleDateString('en-US')
}

// 从邮件扩展中提取 AI 元数据
function loadAIMetadata() {
  if (!previewEmail.value) {
    aiMeta.value = null
    return
  }

  const ext = (previewEmail.value.extensions || []).find((e) => {
    const name = e?.extensionName || e?.id || ''
    return typeof name === 'string' && name.includes('ai.mail.meta')
  })

  aiMeta.value = ext || null
}

// 优先级徽章样式
async function handlePreviewAction(action) {
  previewActionsOpen.value = false
  if (!selectedEmailId.value) return

  try {
    aiAnalysisLoading.value = true
    if (action === 'reclassify') {
      await apiClient.reclassifyEmail(selectedEmailId.value)
      fbMessage.value = 'Reclassification succeeded'
      fbStatus.value = 'success'
    } else if (action === 'force') {
      await apiClient.forceReingestEmail(selectedEmailId.value)
      fbMessage.value = 'Force reingest succeeded'
      fbStatus.value = 'success'
    }
    // 重新加载邮件
    previewEmail.value = await apiClient.getEmail(selectedEmailId.value)
    loadAIMetadata()

    // 3秒后清除消息
    setTimeout(() => {
      fbMessage.value = ''
      fbStatus.value = null
    }, 3000)
  } catch (error) {
    console.error('Action failed:', error)
    fbMessage.value = 'Action failed: ' + (error.message || 'Unknown error')
    fbStatus.value = 'error'
    setTimeout(() => {
      fbMessage.value = ''
      fbStatus.value = null
    }, 3000)
  } finally {
    aiAnalysisLoading.value = false
  }
}

// 提交反馈
async function submitFeedback() {
  if (!selectedEmailId.value) return

  fbSaving.value = true
  try {
    const likeTopics = fbLikeTopicsText.value.split(',').map(s => s.trim()).filter(Boolean)
    const dislikeTopics = fbDislikeTopicsText.value.split(',').map(s => s.trim()).filter(Boolean)

    await apiClient.submitFeedback({
      email_id: selectedEmailId.value,
      categories: fbCategories.value,
      priority: fbPriority.value,
      need_reply: fbNeedReply.value,
      like_topics: likeTopics,
      dislike_topics: dislikeTopics,
      note: fbNote.value,
    })

    fbMessage.value = 'Feedback submitted successfully!'
    fbStatus.value = 'success'
    setTimeout(() => {
      fbMessage.value = ''
      fbStatus.value = null
    }, 3000)
  } catch (error) {
    console.error('Feedback submission failed:', error)
    fbMessage.value = 'Submission failed: ' + (error.message || 'Unknown error')
    fbStatus.value = 'error'
    setTimeout(() => {
      fbMessage.value = ''
      fbStatus.value = null
    }, 3000)
  } finally {
    fbSaving.value = false
  }
}

// 重置反馈表单
function resetFeedback() {
  fbCategories.value = [...(previewEmail.value?.categories || [])]
  fbPriority.value = aiMeta.value?.priority || 'Uninteresting'
  fbNeedReply.value = !!aiMeta.value?.need_reply
  fbLikeTopicsText.value = ''
  fbDislikeTopicsText.value = ''
  fbNote.value = ''
}

// 优先级徽章样式
function priorityBadgeClass(priority) {
  if (priority === 'High') return 'bg-red-100 text-red-700 dark:bg-red-500/20 dark:text-red-200'
  if (priority === 'Low') return 'bg-slate-200 text-slate-700 dark:bg-slate-600/40 dark:text-slate-200'
  if (priority === 'Uninteresting') return 'bg-gray-50 text-gray-500 dark:bg-transparent dark:text-gray-400'
  return 'bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-200'
}

// 分类徽章样式
function categoryBadgeClass(category) {
  const categoryColors = {
    'Academic': 'bg-blue-100 text-blue-700 border-blue-200 dark:bg-blue-500/20 dark:text-blue-200 dark:border-blue-500/30',
    'Course': 'bg-green-100 text-green-700 border-green-200 dark:bg-green-500/20 dark:text-green-200 dark:border-green-500/30',
    'Administrative': 'bg-purple-100 text-purple-700 border-purple-200 dark:bg-purple-500/20 dark:text-purple-200 dark:border-purple-500/30',
    'Association': 'bg-orange-100 text-orange-700 border-orange-200 dark:bg-orange-500/20 dark:text-orange-200 dark:border-orange-500/30',
    'Promotion': 'bg-gray-100 text-gray-700 border-gray-200 dark:bg-gray-500/20 dark:text-gray-200 dark:border-gray-500/30',
    'Task': 'bg-red-100 text-red-700 border-red-200 dark:bg-red-500/20 dark:text-red-200 dark:border-red-500/30',
    'Notification': 'bg-cyan-100 text-cyan-700 border-cyan-200 dark:bg-cyan-500/20 dark:text-cyan-200 dark:border-cyan-500/30',
    'Lecture': 'bg-pink-100 text-pink-700 border-pink-200 dark:bg-pink-500/20 dark:text-pink-200 dark:border-pink-500/30',
    'Event': 'bg-yellow-100 text-yellow-700 border-yellow-200 dark:bg-yellow-500/20 dark:text-yellow-200 dark:border-yellow-500/30'
  }
  return categoryColors[category] || 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-500/20 dark:text-slate-200 dark:border-slate-500/30'
}
</script>

<style scoped>
/* 让 v-html 渲染的邮件 HTML 能占满容器宽度，并对常见邮件结构进行自适应处理 */
.email-html {
  width: 100%;
  display: block;
  /* 避免外层有未知的居中宽度限制 */
  margin: 0;
}

/* 典型邮件使用 table 固定宽度，强制 100% 铺满 */
.email-html table {
  width: 100% !important;
  table-layout: auto;
  border-collapse: collapse;
}

.email-html td,
.email-html th {
  word-break: break-word;
}

/* 图片与媒体缩放以不溢出容器 */
.email-html img,
.email-html video,
.email-html canvas,
.email-html svg,
.email-html iframe {
  max-width: 100% !important;
  height: auto !important;
}

/* 文本长链接和连续英文的断行策略，防止撑破 */
.email-html a,
.email-html p,
.email-html div,
.email-html span {
  overflow-wrap: anywhere;
  word-break: break-word;
}

/* 去掉 blockquote 等默认的过大左右间距，靠齐容器 */
.email-html blockquote {
  margin-left: 0;
  margin-right: 0;
}

/* 如果邮件里自带 .prose 或内联 max-width，避免再次限制 */
.email-html,
.email-html * {
  max-width: 100% !important;
}
</style>
