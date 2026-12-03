import { http } from './http'
import type { Product, ProductCreate, ProductUpdate, ProductListParams, ProductListResponse } from '../types/product'

// 查询指定空间的产品列表；params 是分页和状态筛选条件。
export async function listProducts(workspaceId: string, params: ProductListParams = {}): Promise<ProductListResponse> {
  const response = await http.get<ProductListResponse>(`/workspaces/${workspaceId}/products`, { params })
  return response.data
}

// 在指定空间创建产品；data 是编号、名称、描述。
export async function createProduct(workspaceId: string, data: ProductCreate): Promise<Product> {
  const response = await http.post<Product>(`/workspaces/${workspaceId}/products`, data)
  return response.data
}

// 修改指定空间中的产品；data 包含编辑前取得的版本号。
export async function updateProduct(workspaceId: string, productId: string, data: ProductUpdate): Promise<Product> {
  const response = await http.put<Product>(`/workspaces/${workspaceId}/products/${productId}`, data)
  return response.data
}

// 归档指定空间中的产品；version 用于检查数据是否已被别人修改。
export async function archiveProduct(workspaceId: string, productId: string, version: number): Promise<Product> {
  const response = await http.post<Product>(`/workspaces/${workspaceId}/products/${productId}/archive`, { version })
  return response.data
}

// 详情复用产品查询与按权限过滤的关联信息。
export async function readProduct(workspaceId: string, productId: string): Promise<Product> {
  return (await http.get<Product>(`/workspaces/${workspaceId}/products/${productId}`)).data
}
export async function productSupportInfo(workspaceId: string, productId: string, page = 1, q = '') {
  return (
    await http.get<{
      bases: import('../types/knowledgeBase').KnowledgeBase[]
      documents: import('../types/document').DocumentItem[]
      document_total: number
      tickets: import('./tickets').ManagedTicket[]
      ticket_total: number
    }>(`/workspaces/${workspaceId}/products/${productId}/support-info`, { params: { page, q: q || undefined } })
  ).data
}
