<script setup lang="ts">
import { nextTick, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import ResourceActions from './ResourceActions.vue'
import { requestError } from '../../utils/requestError'

const props = defineProps<{
  title: string
  updatedAt?: string
  selected: boolean
  agent?: boolean
  rename: (name: string) => Promise<unknown>
  remove: () => Promise<unknown>
}>()
const emit = defineEmits<{ select: []; changed: [action: 'rename' | 'delete'] }>()
const editing = ref(false)
const saving = ref(false)
const name = ref('')
const error = ref('')
const input = ref<HTMLInputElement | null>(null)

// 双击或手机编辑按钮直接修改当前名称。
async function startRename(): Promise<void> {
  name.value = props.title
  error.value = ''
  editing.value = true
  await nextTick()
  input.value?.focus()
  input.value?.select()
}
function cancel(): void {
  if (!saving.value) {
    editing.value = false
    error.value = ''
  }
}
async function save(): Promise<void> {
  if (!editing.value || saving.value) return
  const value = name.value.trim()
  if (!value || value === props.title) {
    cancel()
    return
  }
  saving.value = true
  error.value = ''
  try {
    await props.rename(value)
    editing.value = false
    emit('changed', 'rename')
  } catch (cause) {
    error.value = requestError(cause, '重命名失败，请重试')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="conversation-history-item" :class="{ selected }">
    <template v-if="editing">
      <input
        ref="input"
        v-model="name"
        class="history-name-input"
        :aria-label="`重命名${title}`"
        :disabled="saving"
        maxlength="100"
        @keydown.enter.prevent="save"
        @keydown.esc.stop.prevent="cancel"
        @blur="save"
      />
    </template>
    <template v-else>
      <button
        class="history-item"
        :aria-current="selected ? 'true' : undefined"
        :title="title"
        :aria-label="title"
        @click="emit('select')"
        @dblclick="startRename"
        @keydown.f2.prevent="startRename"
      >
        <AppIcon name="chat" /><span class="history-text"
          ><span>{{ title }}</span
          ><time v-if="updatedAt">{{
            new Date(updatedAt).toLocaleString('zh-CN', {
              month: '2-digit',
              day: '2-digit',
              hour: '2-digit',
              minute: '2-digit',
            })
          }}</time></span
        >
      </button>
      <button
        class="mobile-rename icon-button edit-button"
        :aria-label="`重命名${title}`"
        title="重命名"
        @click="startRename"
      >
        <AppIcon name="edit" />
      </button>
      <ResourceActions :label="title" :rename="rename" :remove="remove" @changed="emit('changed', $event)" />
    </template>
    <p v-if="error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.conversation-history-item {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  min-width: 0;
  border-radius: 5px;
  margin-bottom: 2px;
}
.conversation-history-item :deep(.resource-actions) {
  align-self: stretch;
  display: flex;
  align-items: center;
  padding-right: 4px;
}
.conversation-history-item :deep(summary) {
  padding: 6px;
  background: transparent;
}
.history-item:hover {
  background: transparent;
}
.conversation-history-item:hover {
  background: #f0f1f4;
}
.conversation-history-item.selected {
  background: #eaf0fa;
}
.history-item {
  display: flex;
  justify-content: flex-start;
  flex: 1;
  min-width: 0;
  gap: 8px;
  padding: 8px;
  border: 0;
  background: transparent;
  text-align: left;
  color: var(--text);
  font-size: 12px;
}
.selected .history-item {
  color: var(--primary);
}
.history-item svg {
  flex-shrink: 0;
  width: 15px;
  height: 15px;
}
.history-item span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.history-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.history-text time {
  color: var(--muted);
  font-size: 10px;
  font-weight: 400;
}
.history-name-input {
  min-width: 0;
}
.mobile-rename {
  display: none;
}
p {
  margin: 4px 8px;
  color: var(--danger);
  font-size: 12px;
}
@media (max-width: 640px) {
  .mobile-rename {
    display: inline-flex;
    width: 44px;
    min-height: 44px;
    padding: 12px;
    border: 0;
    background: transparent;
  }
  .history-item {
    font-size: 14px;
  }
}
</style>
