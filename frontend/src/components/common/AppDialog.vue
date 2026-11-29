<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ open: boolean; title: string; busy?: boolean; wide?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
let previousFocus: HTMLElement | null = null

function sync(): void {
  if (!dialog.value) return
  if (props.open && !dialog.value.open) {
    previousFocus = document.activeElement as HTMLElement | null
    dialog.value.showModal()
  } else if (!props.open && dialog.value.open) {
    dialog.value.close()
    previousFocus?.focus()
  }
}
function requestClose(): void {
  if (!props.busy) emit('close')
}
watch(() => props.open, sync, { flush: 'post' })
onMounted(sync)
onBeforeUnmount(() => {
  dialog.value?.close()
  previousFocus?.focus()
})
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      class="app-dialog"
      :class="{ wide }"
      :aria-label="title"
      :aria-busy="busy"
      @cancel.prevent="requestClose"
    >
      <header class="dialog-header">
        <h2>{{ title }}</h2>
        <button type="button" :disabled="busy" aria-label="关闭弹窗" @click="requestClose">
          <AppIcon name="close" />
        </button>
      </header>
      <div class="dialog-content"><slot /></div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.app-dialog {
  width: min(620px, calc(100vw - 32px));
  max-height: calc(100dvh - 48px);
  padding: 0;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  background: white;
  color: #172033;
  box-shadow: 0 24px 80px #17203333;
  overflow: auto;
}
.app-dialog::backdrop {
  background: #17203366;
}
.app-dialog.wide {
  width: min(960px, calc(100vw - 32px));
}
.wide .dialog-header h2 {
  min-width: 0;
  overflow-wrap: anywhere;
}
.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 24px;
  border-bottom: 1px solid #edf0f5;
  background: #fafbfd;
}
h2 {
  margin: 0;
  font-size: 20px;
}
.dialog-header button {
  display: flex;
  padding: 6px;
  border: none;
  color: #64748b;
  background: transparent;
  border-radius: 8px;
}
.dialog-header button:hover:not(:disabled) {
  background: #eaf0f8;
  color: #1e293b;
}
.dialog-content {
  padding: 24px;
}
@media (max-width: 640px) {
  .dialog-header {
    padding: 16px;
  }
  .dialog-content {
    padding: 16px;
  }
}
</style>
