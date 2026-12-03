<script setup lang="ts">
import { ref } from 'vue'
import { onClickOutside, useEventListener } from '@vueuse/core'
import AppIcon from './AppIcon.vue'
import AppDialog from './AppDialog.vue'
import { requestError } from '../../utils/requestError'
const props = defineProps<{
  label: string
  inline?: boolean
  icons?: boolean
  maxLength?: number
  suffix?: string
  rename?: (name: string) => Promise<unknown>
  remove?: () => Promise<unknown>
  warning?: string
}>()
const emit = defineEmits<{ changed: [action: 'rename' | 'delete'] }>()
const action = ref<'rename' | 'delete' | null>(null)
const value = ref('')
const busy = ref(false)
const error = ref('')
const menu = ref<HTMLDetailsElement | null>(null)
onClickOutside(menu, () => {
  if (menu.value) menu.value.open = false
})
useEventListener(document, 'keydown', (event) => {
  if (event.key === 'Escape' && menu.value) menu.value.open = false
})
function open(next: 'rename' | 'delete'): void {
  if (menu.value) menu.value.open = false
  value.value =
    props.suffix && props.label.toLowerCase().endsWith(props.suffix.toLowerCase())
      ? props.label.slice(0, -props.suffix.length)
      : props.label
  error.value = ''
  action.value = next
}
async function submit(): Promise<void> {
  if (busy.value || (action.value === 'rename' && !value.value.trim())) return
  busy.value = true
  error.value = ''
  try {
    const current = action.value!
    if (current === 'rename') await props.rename?.(value.value.trim() + (props.suffix || ''))
    else await props.remove?.()
    action.value = null
    window.dispatchEvent(new Event('management-changed'))
    emit('changed', current)
  } catch (cause) {
    error.value = requestError(cause, '操作失败，请刷新状态后重试')
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <span class="resource-actions" @click.stop>
    <span v-if="icons" class="icon-actions">
      <button
        v-if="remove"
        class="compact-icon quiet-button delete-icon"
        :aria-label="`删除${label}`"
        title="删除对话"
        @click="open('delete')"
      >
        <AppIcon name="trash" />
      </button>
    </span>
    <span v-else-if="inline" class="inline-actions"
      ><button class="edit-button" v-if="rename" :aria-label="`重命名${label}`" @click="open('rename')">
        <AppIcon name="edit" />重命名</button
      ><button v-if="remove" class="danger" :aria-label="`删除${label}`" @click="open('delete')">
        <AppIcon name="trash" />删除
      </button></span
    >
    <details v-else ref="menu">
      <summary :aria-label="`${label}的更多操作`">⋯</summary>
      <div class="action-menu">
        <button class="edit-button" v-if="rename" type="button" :aria-label="`重命名${label}`" @click="open('rename')">
          <AppIcon name="edit" />重命名
        </button>
        <button v-if="remove" type="button" class="danger" :aria-label="`删除${label}`" @click="open('delete')">
          <AppIcon name="trash" />删除
        </button>
      </div>
    </details>
    <AppDialog
      :open="!!action"
      :title="action === 'rename' ? '重命名' : '确认删除'"
      :busy="busy"
      @close="action = null"
    >
      <form @submit.prevent="submit">
        <label v-if="action === 'rename'"
          >名称<span class="rename-field"
            ><input
              autofocus
              v-model="value"
              aria-label="新名称"
              :maxlength="(maxLength || 100) - (suffix?.length || 0)"
              required
              :disabled="busy"
            /><span v-if="suffix" class="extension" aria-label="文件类型，不可修改">{{
              suffix.slice(1).toUpperCase()
            }}</span></span
          ></label
        >
        <p v-else>确定删除“{{ label }}”？{{ warning || '删除后将不再显示，已有正式业务记录保留。' }}</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <footer class="dialog-actions">
          <button type="button" :disabled="busy" @click="action = null">取消</button
          ><button
            type="submit"
            :class="action === 'delete' ? 'danger primary-danger' : 'primary'"
            :disabled="busy || (action === 'rename' && !value.trim())"
          >
            {{ busy ? '提交中…' : '确定' }}
          </button>
        </footer>
      </form>
    </AppDialog>
  </span>
</template>
<style scoped>
.rename-field {
  display: flex;
  align-items: center;
  gap: 8px;
}
.rename-field input {
  min-width: 0;
  flex: 1;
}
.extension {
  flex: none;
  padding: 4px 8px;
  border-radius: 4px;
  background: var(--surface-hover);
  color: var(--muted);
  font-size: 12px;
}
.icon-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
@media (max-width: 640px) {
  .icon-actions .compact-icon {
    width: 48px;
    min-height: 48px;
    padding: 14px;
  }
}

.inline-actions {
  display: flex;
  gap: 8px;
}
.inline-actions button {
  white-space: nowrap;
}
.resource-actions {
  display: inline-flex;
  flex: 0 0 auto;
  position: relative;
}
.resource-actions summary {
  list-style: none;
  cursor: pointer;
  padding: 7px 12px;
  font-weight: 700;
  border-radius: var(--radius-control);
}
.resource-actions summary:hover {
  background: var(--surface-hover);
}
.action-menu {
  position: absolute;
  right: 0;
  z-index: 15;
  min-width: 100px;
  display: grid;
  padding: 5px;
  background: var(--surface);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-dialog);
  border-radius: var(--radius-control);
}
.action-menu button {
  border: 0;
  text-align: left;
  background: var(--surface);
  white-space: nowrap;
}
[role='alert'] {
  color: var(--danger);
}
</style>
