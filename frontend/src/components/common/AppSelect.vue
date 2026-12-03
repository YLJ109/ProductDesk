<script setup lang="ts" generic="T extends string">
import { computed, nextTick, onBeforeUnmount, ref, useAttrs, useId, watch } from 'vue'
import { useEventListener } from '@vueuse/core'
import AppIcon from './AppIcon.vue'

defineOptions({ inheritAttrs: false })
const attrs = useAttrs()
const props = withDefaults(
  defineProps<{
    modelValue: T
    options: ReadonlyArray<{ value: T; label: string }>
    icon?: 'grid' | 'book'
    disabled?: boolean
    placeholder?: string
  }>(),
  { placeholder: '请选择' },
)
const emit = defineEmits<{ 'update:modelValue': [value: T]; change: [value: T] }>()
const trigger = ref<HTMLButtonElement>()
const menu = ref<HTMLElement>()
const opened = ref(false)
const active = ref(0)
const listId = useId()
const label = computed(
  () => props.options.find((option) => option.value === props.modelValue)?.label ?? props.placeholder,
)
const position = ref({ left: '0px', top: '0px', width: '200px', maxHeight: '260px' })

function close(): void {
  menu.value?.hidePopover()
  opened.value = false
}
function scrollActive(): void {
  void nextTick(() => document.getElementById(`${listId}-${active.value}`)?.scrollIntoView({ block: 'nearest' }))
}
async function open(): Promise<void> {
  if (props.disabled || trigger.value?.matches(':disabled') || !props.options.length) return
  const box = trigger.value!.getBoundingClientRect()
  const below = window.innerHeight - box.bottom - 12
  const height = Math.min(260, props.options.length * 42 + 12)
  const above = below < height && box.top > below
  position.value = {
    left: `${Math.max(8, Math.min(box.left, window.innerWidth - box.width - 8))}px`,
    top: `${above ? Math.max(8, box.top - height - 6) : box.bottom + 6}px`,
    width: `${Math.min(box.width, window.innerWidth - 16)}px`,
    maxHeight: `${Math.max(80, above ? Math.min(height, box.top - 14) : Math.min(height, below))}px`,
  }
  active.value = Math.max(
    0,
    props.options.findIndex((option) => option.value === props.modelValue),
  )
  opened.value = true
  await nextTick()
  menu.value?.showPopover()
  scrollActive()
}
function choose(index: number): void {
  const option = props.options[index]
  if (!option || props.disabled) return
  emit('update:modelValue', option.value)
  emit('change', option.value)
  close()
  trigger.value?.focus()
}
function keydown(event: KeyboardEvent): void {
  if (event.key === 'Tab') {
    close()
    return
  }
  if (event.key === 'Escape' && opened.value) {
    event.preventDefault()
    event.stopPropagation()
    close()
    return
  }
  if (['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter', ' '].includes(event.key)) {
    event.preventDefault()
    if (!opened.value) {
      void open()
      return
    }
    if (event.key === 'Enter' || event.key === ' ') {
      choose(active.value)
      return
    }
    if (event.key === 'Home') active.value = 0
    else if (event.key === 'End') active.value = props.options.length - 1
    else
      active.value = (active.value + (event.key === 'ArrowDown' ? 1 : -1) + props.options.length) % props.options.length
    scrollActive()
  } else if (opened.value && event.key.length === 1) {
    const found = props.options.findIndex((option) =>
      option.label.toLocaleLowerCase().startsWith(event.key.toLocaleLowerCase()),
    )
    if (found >= 0) {
      active.value = found
      scrollActive()
    }
  }
}
function outside(event: PointerEvent): void {
  if (!trigger.value?.contains(event.target as Node) && !menu.value?.contains(event.target as Node)) close()
}
function scroll(event: Event): void {
  if (!menu.value?.contains(event.target as Node)) close()
}
useEventListener(document, 'pointerdown', outside) // 统一由 VueUse 管理监听生命周期
useEventListener(window, 'resize', close)
useEventListener(window, 'scroll', scroll, { capture: true })
watch(
  () => props.disabled,
  (value) => {
    if (value) close()
  },
)
watch(
  () => [props.modelValue, props.options.map((option) => option.value)],
  () => {
    if (!opened.value) return
    if (!props.options.length) {
      close()
      return
    }
    const selected = props.options.findIndex((option) => option.value === props.modelValue)
    active.value = selected >= 0 ? selected : Math.min(active.value, props.options.length - 1)
    scrollActive()
  },
  { deep: true, flush: 'sync' },
)
onBeforeUnmount(close)
</script>

<template>
  <button
    v-bind="attrs"
    ref="trigger"
    class="app-select"
    type="button"
    role="combobox"
    aria-haspopup="listbox"
    :aria-expanded="opened"
    :aria-controls="listId"
    :aria-activedescendant="opened ? `${listId}-${active}` : undefined"
    :disabled="disabled"
    @click="opened ? close() : open()"
    @keydown="keydown"
  >
    <AppIcon v-if="icon" :name="icon" class="select-leading-icon" />
    <span class="select-label">{{ label }}</span><AppIcon name="chevron" :class="{ rotated: opened }" />
  </button>
  <!-- 阻止外层 label 的默认激活，否则选中关闭后会再次点击触发按钮。 -->
  <div
    :id="listId"
    ref="menu"
    popover="manual"
    role="listbox"
    class="select-menu"
    :style="position"
    @click.stop.prevent
    @pointerdown.prevent
  >
    <div
      v-for="(option, index) in options"
      :id="`${listId}-${index}`"
      :key="option.value"
      role="option"
      :aria-selected="option.value === modelValue"
      class="select-option"
      :class="{ focused: index === active }"
      @pointermove="active = index"
      @click.stop.prevent="choose(index)"
    >
      <span>{{ option.label }}</span><AppIcon v-if="option.value === modelValue" name="check" />
    </div>
  </div>
</template>

<style scoped>
.app-select {
  position: relative;
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: var(--control-height);
  padding: 5px 10px;
  text-align: left;
  font-size: 14px;
  font-weight: 400;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  color: var(--text);
  box-shadow: none;
}
.select-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.app-select > .auth-icon {
  width: 16px;
  height: 16px;
  color: var(--muted);
  flex-shrink: 0;
  transition: transform 0.15s;
}
.rotated {
  transform: rotate(180deg);
}
.select-menu {
  position: fixed;
  inset: auto;
  margin: 0;
  padding: 5px;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--surface);
  color: var(--text);
  box-shadow: var(--shadow-dialog);
  font-size: 14px;
  font-weight: 400;
  text-align: left;
}
.select-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: var(--control-height);
  padding: 5px 8px;
  border-radius: var(--radius-control);
  cursor: pointer;
}
.select-option span {
  overflow-wrap: anywhere;
}
.select-option svg {
  flex-shrink: 0;
}
.select-option.focused {
  background: var(--surface-hover);
}
.select-option[aria-selected='true'] {
  background: var(--primary-soft);
  color: var(--primary);
  font-weight: 600;
}
</style>
