import { onBeforeUnmount, ref, type Ref } from 'vue'
import { listConversations } from '../api/conversations'
import type { Conversation } from '../types/conversation'
import { requestError } from '../utils/requestError'

// 历史读取拥有页码、去重、失败和过期响应；页面保留选中与导航职责。
export function useConversationHistory(
  workspaceId: Ref<string>,
  baseId: Ref<string>,
  mode: Conversation['mode'],
  restoreSelection: (id: string) => void,
) {
  const conversations = ref<Conversation[]>([])
  const historyError = ref('')
  const historyLoading = ref(false)
  const historyPage = ref(1)
  const historyTotal = ref(0)
  let historyRequest = 0
  let disposed = false
  onBeforeUnmount(() => {
    disposed = true
    historyRequest++
  })
  function resetHistory(): void {
    historyError.value = ''
    historyRequest++
    conversations.value = []
    historyTotal.value = 0
    historyPage.value = 1
    historyLoading.value = false
  }
  async function loadConversations(more = false, restore = false, preferred = ''): Promise<void> {
    const sequence = ++historyRequest
    historyError.value = ''
    if (!workspaceId.value || !baseId.value) {
      conversations.value = []
      historyTotal.value = 0
      historyPage.value = 1
      historyLoading.value = false
      return
    }
    historyLoading.value = true
    const page = more ? historyPage.value + 1 : 1
    try {
      const result = await listConversations(workspaceId.value, baseId.value, mode, page)
      if (disposed || sequence !== historyRequest) return
      conversations.value = more
        ? [...conversations.value, ...result.items].filter(
            (item, index, all) => all.findIndex((row) => row.id === item.id) === index,
          )
        : result.items
      historyPage.value = page
      historyTotal.value = result.total
      if (restore) {
        const id = preferred || result.items[0]?.id || ''
        restoreSelection(id)
      }
    } catch (cause) {
      if (!disposed && sequence === historyRequest) historyError.value = requestError(cause, '对话列表加载失败')
    } finally {
      if (!disposed && sequence === historyRequest) historyLoading.value = false
    }
  }

  return { conversations, historyError, historyLoading, historyPage, historyTotal, loadConversations, resetHistory }
}
