<script setup lang="ts">
// 全项目共用 24px 线性图标；业务组件只设置尺寸和语义颜色。
const paths = {
  home: 'M3 10.5 12 3l9 7.5V21h-6v-7H9v7H3z',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  chat: 'M4 4h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H9l-5 4v-4H3V5a1 1 0 0 1 1-1z',
  book: 'M3 3h7v18H3z M10 3h4v18h-4 M14 3h7v18h-7',
  file: 'M5 2h9l5 5v15H5z M14 2v6h5 M8 12h8 M8 16h8',
  clipboard: 'M8 4H4v18h16V4h-4 M8 2h8v5H8z M8 11h8 M8 15h8 M8 19h5',
  sparkles:
    'M12 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M5 16a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M19 16a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M12 8v4 M5 16v-4h14v4',
  bot: 'M8 7h8a5 5 0 0 1 5 5v6H3v-6a5 5 0 0 1 5-5z M12 7V3 M10 3h4 M7 12v2 M17 12v2 M9 18v3 M15 18v3 M1 11v5 M23 11v5',
  user: 'M16 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M3 22v-3a9 9 0 0 1 18 0v3',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M15 15l6 6',
  send: 'm22 2-7 20-4-9-9-4 20-7z M11 13 22 2',
  layers: 'm12 2 10 6-10 6L2 8l10-6z M2 12l10 6 10-6 M2 16l10 6 10-6',
  box: 'm12 2 10 5v10l-10 5L2 17V7l10-5z M2 7l10 5 10-5 M12 12v10 M7 4.5l10 5',
  copy: 'M8 8h13v14H8z M17 8V2H3v14h5',
  external: 'M14 3h7v7 M21 3l-11 11 M10 3H3v18h18v-7',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 11v6 M12 7h.01',
  check: 'm5 12 4 4L19 6',
  attachment: 'm8 13 7-7a3 3 0 0 1 4 4l-9 9a5 5 0 0 1-7-7L14 1 M6 15l9-9',
  settings:
    'm9 3 1-2h4l1 2 2 1 2-1 3 4-2 2v3l2 2-3 4-2-1-2 1-1 3h-4l-1-3-2-1-2 1-3-4 2-2V9L2 7l3-4 2 1 2-1z M16 11a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  mail: 'M2 4h20v16H2z M2 5l10 8L22 5',
  lock: 'M5 10h14v12H5z M8 10V6a4 4 0 0 1 8 0v4 M12 15v3',
  shield: 'm12 2 9 4v6c0 6-9 10-9 10S3 18 3 12V6l9-4z m-5 10 3 3 7-7',
  arrow: 'M3 12h18 M15 6l6 6-6 6',
  refresh: 'M20 7v5h-5 M20 12a8 8 0 1 0-2.34 5.66',
  close: 'M5 5l14 14 M19 5 5 19',
  chevron: 'm6 9 6 6 6-6',
  logout: 'M9 3H3v18h6 M9 12h13 M16 6l6 6-6 6',
  plus: 'M12 4v16 M4 12h16',
  trash: 'M3 5h18 M8 5V2h8v3 M5 5l1 17h12l1-17 M10 9v9 M14 9v9',
  edit: 'M3 16v5h5L21 8l-5-5L3 16z M13 6l5 5',
}
defineProps<{ name: keyof typeof paths }>()
</script>

<template>
  <svg
    class="auth-icon"
    :class="{ 'refresh-icon': name === 'refresh' }"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.7"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="paths[name]" />
  </svg>
</template>

<style scoped>
.auth-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  vertical-align: middle;
}
.refresh-icon {
  width: 16px;
  height: 16px;
}
</style>
