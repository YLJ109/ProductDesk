<script setup lang="ts">
import AppIcon from './AppIcon.vue'
const query = defineModel<string>({ default: '' })
defineProps<{ label: string; disabled?: boolean }>()
const emit = defineEmits<{ search: [] }>()
function clear(): void {
  query.value = ''
  emit('search')
}
</script>
<template>
  <form class="table-search" role="search" :aria-label="label" @submit.prevent="emit('search')">
    <div class="table-search-field">
      <button class="quiet-button" type="submit" :disabled="disabled" aria-label="搜索">
        <AppIcon name="search" />
      </button>
      <input
        v-model="query"
        type="search"
        :aria-label="label"
        :placeholder="label"
        maxlength="100"
        :disabled="disabled"
      />
    </div>
    <button v-if="query" type="button" :disabled="disabled" @click="clear">清空</button>
  </form>
</template>
