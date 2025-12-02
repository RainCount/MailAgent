<script setup>
import { RouterView } from 'vue-router'
import { provide, ref, watch, onMounted, onUnmounted } from 'vue'

const STORAGE_KEY = 'mail-agent-theme'
const theme = ref('light')

if (typeof window !== 'undefined') {
  const stored = window.localStorage.getItem(STORAGE_KEY)
  if (stored === 'light' || stored === 'dark') {
    theme.value = stored
  } else if (window.matchMedia('(prefers-color-scheme: dark)').matches) {
    theme.value = 'dark'
  }
}

function applyTheme(mode) {
  if (typeof document === 'undefined') return
  const isDark = mode === 'dark'
  document.documentElement.classList.toggle('dark', isDark)
  document.documentElement.classList.toggle('light', !isDark)
  document.documentElement.dataset.theme = isDark ? 'dark' : 'light'
}

function setTheme(mode) {
  theme.value = mode === 'dark' ? 'dark' : 'light'
}

function toggleTheme() {
  setTheme(theme.value === 'dark' ? 'light' : 'dark')
}

watch(
  theme,
  (mode) => {
    applyTheme(mode)
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(STORAGE_KEY, mode)
    }
  },
  { immediate: true }
)

let cleanup = null

onMounted(() => {
  if (typeof window === 'undefined') return
  const media = window.matchMedia('(prefers-color-scheme: dark)')
  const handle = (event) => {
    if (!window.localStorage.getItem(STORAGE_KEY)) {
      setTheme(event.matches ? 'dark' : 'light')
    }
  }
  media.addEventListener('change', handle)
  cleanup = () => media.removeEventListener('change', handle)
})

onUnmounted(() => {
  if (cleanup) cleanup()
})

provide('themeMode', {
  theme,
  setTheme,
  toggleTheme,
})
</script>

<template>
  <div id="app" class="h-screen overflow-hidden bg-app-surface text-app-body antialiased">
    <RouterView />
  </div>
</template>
