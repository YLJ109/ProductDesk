import { http } from './http' // 统一请求工具，已处理 Cookie 和 CSRF
import type { KnowledgeBase, KnowledgeBaseCreate } from '../types/knowledgeBase'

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
