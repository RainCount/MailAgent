<template>
  <article
    class="email-card group cursor-pointer border-b border-app-subtle bg-app-card px-4 py-3 transition-all duration-200 hover:bg-app-muted/30"
    :class="{
      'ring-1 ring-blue-500 ring-inset shadow-sm': active,
      'font-semibold': !email.isRead
    }"
    role="button"
    tabindex="0"
    @click="$emit('click', email)"
    @dblclick="$emit('dblclick', email)"
    @keyup.enter="$emit('click', email)"
  >
    <div class="flex items-start gap-3">
      <!-- 未读指示器 -->
      <div class="mt-1.5 shrink-0">
        <span v-if="!email.isRead" class="inline-flex h-2 w-2 rounded-full bg-blue-500" aria-label="Unread"></span>
        <span v-else class="inline-flex h-2 w-2" aria-label="Read"></span>
      </div>

      <!-- 邮件内容 -->
      <div class="min-w-0 flex-1">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0 flex-1">
            <h3 class="truncate text-sm text-app-strong" :class="{ 'font-semibold': !email.isRead }">
              {{ email.subject || '(No Subject)' }}
            </h3>
            <p class="mt-0.5 truncate text-xs text-app-muted">
              {{ email.from?.emailAddress?.name || email.from?.emailAddress?.address }}
            </p>
          </div>
          <div class="shrink-0 text-right">
            <span class="text-[11px] text-app-muted">{{ formatDate(email.receivedDateTime) }}</span>
          </div>
        </div>

        <!-- 预览文本 -->
        <p class="mt-1.5 line-clamp-2 text-xs text-app-muted">
          {{ email.bodyPreview }}
        </p>

        <!-- 标签和指示器 -->
        <div class="mt-2 flex flex-wrap items-center gap-2">
          <!-- 优先级 -->
          <span v-if="priority" :class="['text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded', priorityClasses]">
            {{ priority }}
          </span>

          <!-- 标记 -->
          <span v-if="isFlagged" class="text-xs" title="Flagged">🚩</span>

          <!-- 附件 -->
          <span v-if="email.hasAttachments" class="text-xs" title="Has attachments">📎</span>

          <!-- 分类 -->
          <span
            v-for="category in email.categories?.slice(0, 2)"
            :key="category"
            :class="['inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-medium border', categoryBadgeClass(category)]"
          >
            {{ category }}
          </span>
        </div>
      </div>
    </div>
  </article>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  email: {
    type: Object,
    required: true,
  },
  active: {
    type: Boolean,
    default: false,
  },
})

defineEmits(['click', 'dblclick'])

const priority = computed(() => {
  const ext = (props.email.extensions || []).find((e) => {
    const name = e?.extensionName || e?.id || ''
    return typeof name === 'string' && name.includes('ai.mail.meta')
  })
  return ext?.priority
})

const isFlagged = computed(() => props.email?.flag?.flagStatus === 'flagged')

const priorityClasses = computed(() => {
  if (priority.value === 'High') return 'bg-red-100/80 text-red-700 dark:bg-red-500/20 dark:text-red-200'
  if (priority.value === 'Low') return 'bg-slate-200 text-slate-700 dark:bg-slate-600/40 dark:text-slate-200'
  return 'bg-amber-100/80 text-amber-700 dark:bg-amber-500/20 dark:text-amber-200'
})

const categoryBadgeClass = (category) => {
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

function formatDate(dateString) {
  if (!dateString) return ''
  const date = new Date(dateString)
  const now = new Date()
  const diffMs = now - date
  const diffMins = Math.floor(diffMs / 60000)
  const diffHours = Math.floor(diffMs / 3600000)
  const diffDays = Math.floor(diffMs / 86400000)

  if (diffMins < 60) return `${diffMins} minutes ago`
  if (diffHours < 24) return `${diffHours} hours ago`
  if (diffDays < 7) return `${diffDays} days ago`

  return date.toLocaleDateString('en-US')
}
</script>

<style scoped>
.line-clamp-2 {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-clamp: 2;
}
</style>
