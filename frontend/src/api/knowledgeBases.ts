import { responseError } from '../utils/requestError'
import { http } from './http' // 统一请求工具，已处理 Cookie 和 CSRF
import type {
  KnowledgeBase,
  KnowledgeBaseCreate,
  KnowledgeBaseSearchRequest,
  KnowledgeBaseAnswerResponse,
} from '../types/knowledgeBase'

import { fetchEventSource } from '@microsoft/fetch-event-source'
import type { CsrfTokenResponse } from '../types/auth'
import type { KnowledgeBaseAnswerSource } from '../types/knowledgeBase'

// 查询当前用户在指定空间中可见的知识库。
export async function listKnowledgeBases(workspaceId: string): Promise<KnowledgeBase[]> {
  const response = await http.get<KnowledgeBase[]>(`/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases`)

  return response.data // 返回知识库数组，可见范围由后端过滤
}

// 创建知识库，后端会检查当前用户的管理权限。
export async function createKnowledgeBase(workspaceId: string, data: KnowledgeBaseCreate): Promise<KnowledgeBase> {
  const response = await http.post<KnowledgeBase>(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases`,
    data, // 请求正文：名称和可见范围
  )

  return response.data // 返回创建成功的知识库
}

// 根据知识库资料回答，返回回答及编号来源。
export async function askKnowledgeBase(
  workspaceId: string,
  knowledgeBaseId: string,
  data: KnowledgeBaseSearchRequest,
  signal?: AbortSignal,
): Promise<KnowledgeBaseAnswerResponse> {
  const workspace = encodeURIComponent(workspaceId)
  const knowledgeBase = encodeURIComponent(knowledgeBaseId)
  const url = `/workspaces/${workspace}/knowledge-bases/${knowledgeBase}/ask`

  const response = await http.post<KnowledgeBaseAnswerResponse>(url, data, {
    timeout: 180_000, // 问答请求最多等待 3 分钟
    signal, // 关闭弹窗或切换知识库时取消等待
  })

  return response.data
}

export async function streamKnowledgeBaseAnswer(
  workspaceId: string,
  knowledgeBaseId: string,
  data: KnowledgeBaseSearchRequest,
  options: {
    signal: AbortSignal
    onText: (text: string) => void
    onSources: (sources: KnowledgeBaseAnswerSource[]) => void
  },
): Promise<void> {
  const { signal, onText, onSources } = options
  signal.throwIfAborted()

  // fetch 不经过 Axios 拦截器，需要显式取得 CSRF Token。
  const csrf = await http.get<CsrfTokenResponse>('/auth/csrf', { signal })
  signal.throwIfAborted()

  const workspace = encodeURIComponent(workspaceId)
  const knowledgeBase = encodeURIComponent(knowledgeBaseId)
  const url = `${http.defaults.baseURL}/workspaces/${workspace}/knowledge-bases/${knowledgeBase}/ask/stream`
  let finished = false

  await fetchEventSource(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      'X-CSRF-Token': csrf.data.csrf_token,
    },
    body: JSON.stringify(data),
    signal,
    openWhenHidden: true, // 切换标签页时不自动重连并重复生成

    async onopen(response) {
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(responseError(body?.detail, `问答请求失败：${response.status}`))
      }
      if (!response.headers.get('content-type')?.includes('text/event-stream')) {
        throw new Error('服务未返回流式响应')
      }
    },

    onmessage(event) {
      const payload = JSON.parse(event.data)
      if (event.event === 'sources') onSources(payload)
      if (event.event === 'delta') onText(payload.text)
      if (event.event === 'done') finished = true
      if (event.event === 'error') throw new Error(payload.message)
    },

    onclose() {
      if (!finished) throw new Error('连接中断，回答未完成')
    },

    onerror(error) {
      throw error // 禁止自动重试，避免重复调用模型
    },
  })

  signal.throwIfAborted()
}
export async function renameKnowledgeBase(workspaceId: string, id: string, name: string) {
  return (
    await http.patch(`/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(id)}`, {
      name,
    })
  ).data
}
export async function deleteKnowledgeBase(workspaceId: string, id: string) {
  await http.delete(`/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(id)}`)
}

export async function searchProductSources(workspaceId: string, baseId: string, productId: string, query: string) {
  return (
    await http.post<import('../types/knowledgeBase').KnowledgeBaseSearchHit[]>(
      `/workspaces/${workspaceId}/knowledge-bases/${baseId}/search`,
      { query, product_id: productId, top_k: 5 },
    )
  ).data
}
export async function readSourceContext(
  workspaceId: string,
  baseId: string,
  parentId: string,
  versionId: string,
  signal: AbortSignal,
) {
  return (
    await http.get<{
      filename: string
      document_id: string
      version_id: string
      parent_id: string
      sections: { id: string; title: string; content: string }[]
    }>(`/workspaces/${workspaceId}/knowledge-bases/${baseId}/sources/${parentId}`, {
      params: { version_id: versionId },
      signal,
    })
  ).data
}
