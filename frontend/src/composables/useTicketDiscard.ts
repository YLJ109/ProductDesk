import { computed, ref, type Ref } from 'vue'
import { isUnauthorizedRecovery } from '../api/http'
import type { ManagedTicket } from '../types/ticket'

// 草稿保护只管理真实编辑差异、确认结果与浏览器离页提示。
export function useTicketDiscard(
  detail: Ref<ManagedTicket | null>,
  note: Ref<string>,
  nextStatus: Ref<string>,
  assignee: Ref<string>,
  manager: Readonly<Ref<boolean>>,
  saving: Ref<boolean>,
  detailLoading: Ref<boolean>,
  metadataDirty?: Readonly<Ref<boolean>>,
) {
  const dirty = computed(
    () =>
      !!detail.value &&
      (!!note.value.trim() ||
        !!metadataDirty?.value ||
        nextStatus.value !== detail.value.status ||
        (manager.value && assignee.value !== (detail.value.assigned_to || ''))),
  )
  const discardOpen = ref(false)
  let resolveDiscard: ((value: boolean) => void) | undefined
  function confirmDiscard(to?: unknown): Promise<boolean> {
    if (isUnauthorizedRecovery() && (to as { name?: string })?.name === 'login') return Promise.resolve(true)
    if (saving.value || detailLoading.value) return Promise.resolve(false)
    if (!dirty.value) return Promise.resolve(true)
    if (resolveDiscard) return Promise.resolve(false)
    discardOpen.value = true
    return new Promise((resolve) => {
      resolveDiscard = resolve
    })
  }
  function finishDiscard(confirmed: boolean): void {
    discardOpen.value = false
    resolveDiscard?.(confirmed)
    resolveDiscard = undefined
  }
  function beforeUnload(event: BeforeUnloadEvent): void {
    if (dirty.value || saving.value) {
      event.preventDefault()
      event.returnValue = ''
    }
  }

  return { dirty, discardOpen, confirmDiscard, finishDiscard, beforeUnload }
}
