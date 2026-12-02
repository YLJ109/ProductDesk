<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  open: boolean
  title: string
  busy?: boolean
  wide?: boolean
  sheet?: boolean
  contained?: boolean
}>()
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
      :class="{ wide, sheet, contained }"
      :aria-label="title"
      :aria-busy="busy"
      @cancel.prevent="requestClose"
    >
      <header class="dialog-header">
        <h2>{{ title }}</h2>
        <slot name="header-actions" /><button
          type="button"
          :disabled="busy"
          class="quiet-button compact-icon"
          aria-label="关闭弹窗"
          @click="requestClose"
        >
          <AppIcon name="close" />
        </button>
      </header>
      <div class="dialog-content"><slot /></div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.app-dialog {
  width: min(440px, calc(100vw - 40px));
  max-height: calc(100dvh - 48px);
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-dialog);
  background: var(--surface);
  color: var(--text);
  box-shadow: var(--shadow-dialog);
  overflow: auto;
  overscroll-behavior: contain;
}
.app-dialog.contained[open] {
  display: flex;
  flex-direction: column;
  height: min(780px, calc(100dvh - 48px));
  overflow: hidden;
}
.contained .dialog-header {
  flex: none;
}
.contained .dialog-content {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.app-dialog::backdrop {
  background: rgb(15 23 42 / 38%);
}
.app-dialog.wide {
  width: min(900px, calc(100vw - 40px));
}
.dialog-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 20px 12px;
}
.dialog-header h2 {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: 16px;
  font-weight: 650;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.dialog-content {
  padding: 0 20px 20px;
}
@media (max-width: 640px) {
  .app-dialog {
    width: calc(100vw - 32px);
    max-height: calc(100dvh - 32px);
    border-radius: 20px;
  }
  .app-dialog.wide,
  .app-dialog.sheet {
    width: 100%;
    max-width: 100%;
    max-height: 90dvh;
    margin: auto 0 0;
    border-radius: 20px 20px 0 0;
    border-bottom: 0;
    padding-bottom: env(safe-area-inset-bottom);
  }
  .dialog-header {
    padding: 12px 16px 8px 24px;
  }
  .dialog-header > button {
    min-height: 48px;
    width: 48px;
  }
  .dialog-content {
    padding: 0 20px 20px;
  }
}
</style>
