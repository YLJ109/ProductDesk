<script setup lang="ts">
defineProps<{ page: number; totalPages: number; total: number; disabled?: boolean }>()
const emit = defineEmits<{ pageChange: [page: number] }>()
</script>

<template>
  <nav class="pagination" aria-label="列表分页">
    <button type="button" :disabled="disabled || page <= 1" @click="emit('pageChange', page - 1)">上一页</button>
    <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 条</span>
    <button type="button" :disabled="disabled || page >= totalPages" @click="emit('pageChange', page + 1)">
      下一页
    </button>
  </nav>
</template>
