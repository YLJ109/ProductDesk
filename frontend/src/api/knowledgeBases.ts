import { http } from './http' // 统一请求工具，已处理 Cookie 和 CSRF
import type { KnowledgeBase, KnowledgeBaseCreate } from '../types/knowledgeBase'

// 查询当前用户在指定空间中可见的知识库。
export async function listKnowledgeBases(workspaceId: string): Promise<KnowledgeBase[]> {
  const response = await http.get<KnowledgeBase[]>(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases`,
  )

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