# Frontend - Mail Agent

Vue 3 + Vite + Pinia + Tailwind CSS (v4) single-page app for the Mail Agent system.

## Recommended IDE Setup

[VS Code](https://code.visualstudio.com/) + [Vue (Official)](https://marketplace.visualstudio.com/items?itemName=Vue.volar) (and disable Vetur).

## Recommended Browser Setup

- Chromium-based browsers (Chrome, Edge, Brave, etc.):
  - [Vue.js devtools](https://chromewebstore.google.com/detail/vuejs-devtools/nhdogjmejiglipccpnnnanhbledajbpd)
  - [Turn on Custom Object Formatter in Chrome DevTools](http://bit.ly/object-formatters)
- Firefox:
  - [Vue.js devtools](https://addons.mozilla.org/en-US/firefox/addon/vue-js-devtools/)
  - [Turn on Custom Object Formatter in Firefox DevTools](https://fxdx.dev/firefox-devtools-custom-object-formatters/)

## Customize configuration

See [Vite Configuration Reference](https://vite.dev/config/).

## Environment

Set the API base URL in an `.env` file (optional; defaults to `http://localhost:5000`):

```
VITE_API_URL=http://localhost:5000
```

## Project Setup

```sh
npm install
```

### Compile and Hot-Reload for Development

```sh
npm run dev
```

### Compile and Minify for Production

```sh
npm run build
```

### Lint with [ESLint](https://eslint.org/)

```sh
npm run lint

## Features

- Modern UI with Tailwind CSS v4
- Auth flow with Microsoft Device Code via backend APIs
- Inbox view with categories and priority filters
- Chat assistant bubble integrated with backend `/api/chat`

## Authentication

When backend is not logged in to Microsoft Graph, API calls return `401 login_required`.

Use the built-in Login page at `/login`:

1. Click “使用 Microsoft 账号登录”
2. The app shows a device code and opens Microsoft verification URL
3. Complete verification in the Microsoft page
4. The app auto-detects success and redirects to Inbox

You can also use “已登录？点击检测状态” to re-check after completing verification.

Logout is available from the top-right menu in the Inbox.
```
