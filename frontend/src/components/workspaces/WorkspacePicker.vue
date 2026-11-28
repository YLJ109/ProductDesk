<script setup lang="ts">
import AppSelect from '../common/AppSelect.vue'
import AppIcon from '../common/AppIcon.vue'

defineProps<{
  workspaces: ReadonlyArray<{ id: string; name: string }>
  selectedId: string
  loading: boolean
  busy: boolean
  error: string
}>()

const emit = defineEmits<{
  select: [workspaceId: string]
  create: []
  retry: []
}>()

function selectWorkspace(value: string): void {
  if (value) emit('select', value)
}
</script>

<template>
  <section class="workspace-picker" aria-label="工作空间" :aria-busy="loading">
    <p v-if="loading" class="hint" role="status">正在加载空间…</p>
    <div v-else-if="error" class="picker-error" role="alert">
      <p>{{ error }}</p>
      <button type="button" :disabled="busy" @click="emit('retry')"><AppIcon name="refresh" />重新加载</button>
    </div>
    <template v-else-if="workspaces.length">
      <label class="sr-only" for="workspace-select">选择工作空间</label>
      <AppSelect
        id="workspace-select"
        :model-value="selectedId"
        :options="workspaces.map((space) => ({ value: space.id, label: space.name }))"
        placeholder="请选择工作空间"
        :disabled="busy"
        @change="selectWorkspace"
      />
      <button type="button" :disabled="busy" @click="emit('create')"><AppIcon name="plus" />创建空间</button>
    </template>
    <template v-else>
      <p class="hint">你还没有加入任何空间。</p>
      <button class="primary" type="button" :disabled="busy" @click="emit('create')">
        创建第一个空间<AppIcon name="arrow" />
      </button>
    </template>
  </section>
</template>

<style scoped>
.workspace-picker {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
}
button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 40px;
  font-size: 14px;
}
:deep(.app-select) {
  width: 240px;
  max-width: 100%;
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid #d5dce8;
  border-radius: 8px;
  background: white;
  color: #172033;
  font: inherit;
  font-size: 14px;
  text-overflow: ellipsis;
}
:deep(.app-select:focus-visible) {
  outline: 3px solid #93c5fd;
  outline-offset: 2px;
}
.hint {
  margin: 0;
  color: #526480;
  font-size: 14px;
}
.primary {
  background: #2459c4;
  color: white;
  border-color: #2459c4;
}
.picker-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  color: #b91c1c;
}
.picker-error p {
  margin: 0;
}
@media (max-width: 640px) {
  .workspace-picker {
    width: 100%;
  }
  :deep(.app-select) {
    flex: 1;
    min-width: 120px;
    width: 0;
  }
}
</style>
