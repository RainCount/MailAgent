<template>
  <div class="relative min-h-screen overflow-hidden bg-linear-to-br from-[#0f172a] via-[#0e1a2f] to-[#1f2937] text-app-body">
    <div class="pointer-events-none absolute inset-0 opacity-45 app-grid-bg"></div>
    <div class="relative z-10 mx-auto flex min-h-screen w-full max-w-6xl flex-col items-center justify-center px-4 py-12">
      <div class="w-full max-w-lg space-y-8 rounded-3xl border border-app-subtle/70 bg-app-card/85 p-10 shadow-soft backdrop-blur glass-panel">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-3">
            <div class="grid h-12 w-12 place-items-center rounded-2xl bg-brand-gradient text-lg font-semibold text-white shadow-soft floating" aria-hidden="true">MA</div>
            <div>
              <h1 class="text-2xl font-semibold text-app-strong md:text-3xl" v-text="'Mail Agent'" />
              <p class="text-sm text-app-muted" v-text="'Connect Outlook · AI Classification · Smart Suggestions'" />
            </div>
          </div>
          <button
            v-if="auth.loggedIn"
            type="button"
            class="text-xs font-semibold text-brand-strong underline-offset-4 transition hover:underline"
            @click="goInbox"
          >
            Go to Inbox →
          </button>
        </div>

        <p class="text-sm leading-6 text-app-muted" v-text="'Sign in with a Microsoft account to sync mail, enable auto-classification, and interact with the multi-agent assistant.'" />

        <div v-if="showProgress" class="h-1 w-full overflow-hidden rounded-full bg-app-muted/60">
          <div class="h-full w-1/3 bg-brand-gradient animate-[loading-bar_1.4s_ease-in-out_infinite]"></div>
        </div>

        <div v-if="auth.loading" class="flex items-center gap-3 rounded-2xl border border-app-subtle bg-app-muted/60 px-4 py-3 text-sm text-app-muted">
          <span class="inline-flex h-4 w-4 animate-spin rounded-full border-2 border-brand-gradient border-t-transparent" aria-hidden="true"></span>
          <span v-text="'Starting login…'" />
        </div>

        <div v-else-if="auth.deviceFlow.status === 'pending'" class="space-y-6">
          <div class="rounded-3xl border border-blue-200 bg-blue-500/10 px-5 py-4">
            <p class="text-sm font-medium text-blue-200" v-text="auth.deviceFlow.message" />
          </div>
          <div class="flex flex-col gap-4 rounded-3xl border border-app-subtle bg-app-card/80 px-5 py-4 md:flex-row md:items-center md:justify-between">
            <div>
              <div class="text-xs uppercase tracking-wide text-app-muted/70" v-text="'Device code'" />
              <div class="mt-2 flex items-center gap-3">
                <span class="text-3xl font-mono font-semibold tracking-[0.4rem] text-app-strong">{{ auth.deviceFlow.userCode }}</span>
                <button
                  type="button"
                  class="inline-flex items-center gap-1 rounded-full border border-app-subtle bg-app-muted/40 px-3 py-1 text-xs text-app-muted transition hover:border-transparent hover:bg-app-muted/80 hover:text-app-strong"
                  @click="copyCode"
                >
                  <span aria-hidden="true">📋</span>
                  <span>{{ copied ? 'Copied' : 'Copy' }}</span>
                </button>
              </div>
            </div>
            <div class="flex items-center gap-3">
              <img
                v-if="qrCodeUrl"
                :src="qrCodeUrl"
                alt="Microsoft login QR code"
                class="h-28 w-28 rounded-2xl border border-app-subtle bg-white object-contain qr-shadow"
              />
              <a
                :href="auth.deviceFlow.verificationUri"
                target="_blank"
                rel="noopener"
                class="inline-flex items-center gap-2 rounded-2xl bg-brand-gradient px-4 py-3 text-sm font-semibold text-white shadow-soft transition hover:brightness-110"
              >
                Go to sign in
              </a>
            </div>
          </div>
          <p class="text-xs text-app-muted" v-text="'This page polls the authorization status in real-time. Please complete verification in the new window.'" />
        </div>

        <div
          v-else-if="auth.deviceFlow.status === 'failed'"
          class="rounded-3xl border border-red-200 bg-red-500/10 px-5 py-4 text-sm text-red-200 animate-soft-shake"
        >
          Login failed: {{ auth.deviceFlow.error || 'Please try again' }}
        </div>

        <div v-else-if="auth.deviceFlow.status === 'succeeded'" class="confetti-panel rounded-3xl border border-emerald-200 bg-emerald-500/10 px-5 py-4 text-sm text-emerald-100">
          Login succeeded, redirecting...
        </div>

        <div v-else class="space-y-4">
          <button
            type="button"
            class="w-full rounded-2xl bg-brand-gradient px-4 py-3 text-sm font-semibold text-white shadow-soft transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60"
            :disabled="auth.loading"
            @click="startLogin"
          >
            Sign in with Microsoft account
          </button>
          <button
            type="button"
            class="w-full rounded-2xl border border-app-subtle bg-app-card px-4 py-2 text-sm text-app-muted transition hover:border-transparent hover:bg-app-muted/60 hover:text-app-strong"
            @click="check"
          >
            Already signed in? Check status
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
let timer = null
const copied = ref(false)

const showProgress = computed(() => auth.loading || auth.deviceFlow.status === 'pending')

const qrCodeUrl = computed(() => {
  if (!auth.deviceFlow?.verificationUri) return ''
  const encoded = encodeURIComponent(auth.deviceFlow.verificationUri)
  return `https://api.qrserver.com/v1/create-qr-code/?size=160x160&data=${encoded}`
})

onMounted(async () => {
  const ok = await auth.checkStatus()
  if (ok) {
    goInbox()
    return
  }
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})

watch(
  () => auth.deviceFlow.userCode,
  () => {
    copied.value = false
  }
)

async function startLogin() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
  const started = await auth.startLogin()
  if (!started && auth.deviceFlow.status === 'pending') {
    const interval = Math.max(3, auth.deviceFlow.interval || 5) * 1000
    timer = setInterval(async () => {
      const status = await auth.pollLogin()
      if (status === 'succeeded') {
        clearInterval(timer)
        goInbox()
      }
      if (status === 'failed') {
        clearInterval(timer)
      }
    }, interval)
  } else if (auth.deviceFlow.status === 'succeeded') {
    goInbox()
  }
}

async function copyCode() {
  if (!auth.deviceFlow.userCode) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(auth.deviceFlow.userCode)
    } else {
      const el = document.createElement('textarea')
      el.value = auth.deviceFlow.userCode
      document.body.appendChild(el)
      el.select()
      document.execCommand('copy')
      document.body.removeChild(el)
    }
    copied.value = true
    setTimeout(() => (copied.value = false), 1600)
  } catch (error) {
    console.warn('Clipboard copy failed:', error)
    copied.value = false
  }
}

async function check() {
  const ok = await auth.checkStatus()
  if (ok) goInbox()
}

function goInbox() {
  router.replace({ name: 'inbox' })
}
</script>
