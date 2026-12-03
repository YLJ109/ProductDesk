import { ref, watch, type Ref } from 'vue'
import { listTicketActivities } from '../api/tickets'
import type { ManagedTicket } from '../types/ticket'
import { requestError } from '../utils/requestError'

// 活动加载状态独立于处理草稿，详情替换后旧响应自动失效。
export function useTicketActivities(scope: Ref<string>, detail: Ref<ManagedTicket | null>, onDenied: () => void) {
  const loadingActivities = ref(false)
  const activitiesError = ref('')
  let generation = 0
  watch(
    [scope, detail],
    () => {
      generation++
      loadingActivities.value = false
      activitiesError.value = ''
    },
    { flush: 'sync' },
  )
  async function loadMoreActivities(): Promise<void> {
    const target = detail.value
    if (!target?.activities_next_cursor || loadingActivities.value) return
    const current = generation
    loadingActivities.value = true
    activitiesError.value = ''
    try {
      const page = await listTicketActivities(scope.value, target.id, target.activities_next_cursor)
      if (current !== generation) return
      const seen = new Set(target.activities.map((item) => item.id))
      target.activities.push(...page.items.filter((item) => !seen.has(item.id)))
      target.activities_next_cursor = page.next_cursor
    } catch (cause) {
      if (current !== generation) return
      const status = (cause as { response?: { status?: number } }).response?.status
      if (status && [401, 403, 404].includes(status)) onDenied()
      else activitiesError.value = requestError(cause, '处理记录加载失败')
    } finally {
      if (current === generation) loadingActivities.value = false
    }
  }
  return { loadingActivities, activitiesError, loadMoreActivities }
}
