import { http } from './http' // 统一请求工具，写操作自动附带 CSRF Token
import type { DocumentListParams, DocumentListResponse, DocumentUploadResponse } from '../types/document'
import type { DocumentPreviewResponse, DocumentVersion } from '../types/document'

// 查询指定知识库中的文档。
export async function listDocuments(
  workspaceId: string, // 工作空间编号
  knowledgeBaseId: string, // 知识库编号
  params: DocumentListParams = {}, // 分页参数，可省略
): Promise<DocumentListResponse> {
  const response = await http.get<DocumentListResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(knowledgeBaseId)}/documents`,
    { params }, // 转换成 URL 后面的 ?page=1&page_size=10
  )

  return response.data
}

// 上传文件，可选择关联一个产品。
export async function uploadDocument(
  workspaceId: string,
  knowledgeBaseId: string,
  file: File, // 用户从文件选择框选中的文件
  productId?: string, // 可选的产品编号
): Promise<DocumentUploadResponse> {
  const formData = new FormData() // 创建文件表单

  formData.append('file', file) // 字段名与后端的 file 参数一致

  if (productId) {
    formData.append('product_id', productId)
  }

  const response = await http.post<DocumentUploadResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(knowledgeBaseId)}/documents`,
    formData,
    { timeout: 60_000 }, // 上传请求最多等待 60 秒，单位：毫秒
  )

  return response.data
}

// 查询文档最近 100 个版本，最新版本在前。
export async function listDocumentVersions(
  workspaceId: string,
  knowledgeBaseId: string,
  documentId: string,
): Promise<DocumentVersion[]> {
  const response = await http.get<DocumentVersion[]>(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(knowledgeBaseId)}` +
      `/documents/${encodeURIComponent(documentId)}/versions`,
  )
  return response.data
}

// 读取指定版本的解析正文。
export async function getDocumentPreview(
  workspaceId: string,
  knowledgeBaseId: string,
  documentId: string,
  versionId: string,
): Promise<DocumentPreviewResponse> {
  const response = await http.get<DocumentPreviewResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(knowledgeBaseId)}` +
      `/documents/${encodeURIComponent(documentId)}/versions/${encodeURIComponent(versionId)}/preview`,
  )
  return response.data
}
export async function renameDocument(workspaceId: string, baseId: string, id: string, name: string) {
  return (
    await http.patch(
      `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(baseId)}/documents/${encodeURIComponent(id)}`,
      { name },
    )
  ).data
}
export async function deleteDocument(workspaceId: string, baseId: string, id: string) {
  await http.delete(
    `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(baseId)}/documents/${encodeURIComponent(id)}`,
  )
}
