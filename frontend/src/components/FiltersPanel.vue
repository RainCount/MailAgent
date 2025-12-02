<template>
  <section aria-label="Filters" class="space-y-6">
    <!-- 分类筛选 -->
    <div class="space-y-3">
      <h3 class="text-xs font-semibold uppercase tracking-wider text-app-muted">Category</h3>
      <div class="space-y-1">
        <button
          v-for="tab in displayTabs"
          :key="tab"
          type="button"
          class="flex w-full items-center justify-between rounded-lg px-3 py-2 text-sm transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
          :class="categoryClass(tab)"
          :aria-pressed="currentCategory === tab"
          @click="setCategory(tab)"
        >
          <span>{{ tab }}</span>
          <span v-if="currentCategory === tab" class="h-1.5 w-1.5 rounded-full bg-brand-primary" aria-hidden="true"></span>
        </button>
      </div>
    </div>

    <!-- 优先级筛选 -->
    <div class="space-y-3">
      <div class="flex items-center justify-between">
        <h4 class="text-xs font-semibold uppercase tracking-wider text-app-muted">Unread</h4>
        <div>
          <button
            v-if="setUnread"
            type="button"
            class="text-[12px] rounded-lg px-2 py-1 transition"
            :class="currentUnread === true ? 'bg-brand-gradient text-white' : 'bg-transparent text-app-muted hover:bg-app-muted/30'"
            @click="toggleUnread"
          >
            {{ currentUnread === true ? 'Unread only (enabled)' : 'Unread only' }}
          </button>
        </div>
      </div>
    </div>

    <div class="space-y-3">
      <div class="flex items-center justify-between">
        <h4 class="text-xs font-semibold uppercase tracking-wider text-app-muted">Priority</h4>
        <button
          v-if="currentPriority"
          type="button"
          class="text-[10px] text-app-muted hover:text-app-strong"
          @click="setPriority(null)"
        >
          Clear
        </button>
      </div>
      <div class="space-y-1">
        <button
          v-for="priority in priorities"
          :key="priority"
          type="button"
          class="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
          :class="priorityClass(priority)"
          :aria-pressed="currentPriority === priority"
          @click="setPriority(priority)"
        >
          <span class="h-2 w-2 rounded-full" :class="priorityDot(priority)" aria-hidden="true"></span>
          <span class="flex-1 text-left">{{ priority }}</span>
        </button>
      </div>
    </div>
  </section>
</template>

<script setup>
const props = defineProps({
  displayTabs: {
    type: Array,
    default: () => [],
  },
  currentCategory: {
    type: String,
    default: 'All',
  },
  setCategory: {
    type: Function,
    required: true,
  },
  priorities: {
    type: Array,
    default: () => ['High', 'Medium', 'Low', 'Uninteresting'],
  },
  currentPriority: {
    type: String,
    default: null,
  },
  setPriority: {
    type: Function,
    required: true,
  },
  currentUnread: {
    type: [Boolean, null],
    default: null,
  },
  setUnread: {
    type: Function,
    required: false,
  },
})

const categoryClass = (tab) => {
  const isActive = props.currentCategory === tab
  if (isActive) {
    return 'bg-brand-gradient text-white font-medium'
  }
  return 'bg-transparent text-app-muted hover:bg-app-muted/30 hover:text-app-strong'
}

const priorityClass = (priority) => {
  const active = props.currentPriority === priority
  if (!active) {
    return 'bg-transparent text-app-muted hover:bg-app-muted/30'
  }
  if (priority === 'High') return 'bg-red-100 text-red-700 font-medium dark:bg-red-500/20 dark:text-red-200'
  if (priority === 'Low') return 'bg-slate-200 text-slate-700 font-medium dark:bg-slate-600/40 dark:text-slate-200'
  if (priority === 'Uninteresting') return 'bg-gray-50 text-gray-500 font-medium dark:bg-transparent dark:text-gray-400'
  return 'bg-amber-100 text-amber-700 font-medium dark:bg-amber-500/20 dark:text-amber-200'
}

const priorityDot = (priority) => {
  if (priority === 'High') return 'bg-red-500'
  if (priority === 'Low') return 'bg-slate-400'
  if (priority === 'Uninteresting') return 'bg-gray-300'
  return 'bg-amber-500'
}

const toggleUnread = () => {
  if (!props.setUnread) return
  // Toggle between unread-only and all
  const next = props.currentUnread === true ? false : true
  props.setUnread(next === true)
}
</script>
