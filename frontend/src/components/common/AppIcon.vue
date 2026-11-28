<script setup lang="ts">
defineProps<{
  name:
    | 'book'
    | 'mail'
    | 'lock'
    | 'shield'
    | 'arrow'
    | 'refresh'
    | 'close'
    | 'user'
    | 'chevron'
    | 'logout'
    | 'grid'
    | 'plus'
}>()
const paths = {
  book: 'M12 5C9 3 5 3 2 4v15c3-1 7-1 10 1 3-2 7-2 10-1V4c-3-1-7-1-10 1v15',
  user: 'M16 7a4 4 0 1 1-8 0a4 4 0 0 1 8 0 M4 21v-2a8 8 0 0 1 16 0v2',
  chevron: 'M6 9l6 6 6-6',
  logout: 'M9 4H4v16h5 M10 12h11 M17 8l4 4-4 4',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  plus: 'M12 5v14 M5 12h14',
  mail: 'M4 5h16v14H4z M4 6l8 6 8-6',
  lock: 'M5 10h14v11H5z M8 10V6a4 4 0 0 1 8 0v4 M12 14v3',
  shield: 'M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z M8 12l3 3 5-6',
  arrow: 'M4 12h16 M14 6l6 6-6 6',
  refresh: 'M20 11a8 8 0 0 0-14-5L3 9 M3 3v6h6 M4 13a8 8 0 0 0 14 5l3-3 M15 15h6v6',
  close: 'M6 6l12 12 M18 6L6 18',
}
</script>

<template>
  <svg
    class="auth-icon"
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
  width: 19px;
  height: 19px;
  flex-shrink: 0;
  vertical-align: middle;
}
</style>
