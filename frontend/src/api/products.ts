import { http } from './http'
import type { Product, ProductCreate, ProductUpdate, ProductListParams, ProductListResponse } from '../types/product'

// Promise：异步成功后得到产品列表响应。
export async function listProducts(params: ProductListParams = {}): Promise<ProductListResponse> {
  // params 会被 Axios 转成 URL 查询参数。
  const response = await http.get<ProductListResponse>('/products', { params })

  // Axios 响应还包含状态码、响应头等；data 才是后端 JSON 内容。
  return response.data
}


// data（请求数据）作为 JSON 请求体发送。
// Promise<Product>：成功后得到后端创建的完整产品。
export async function createProduct(data: ProductCreate): Promise<Product> {
  const response = await http.post<Product>('/products', data)
  return response.data
}

// productId：要编辑的产品 ID。
// data：完整的可编辑字段，以及读取时的版本号。
export async function updateProduct(productId: string, data: ProductUpdate): Promise<Product> {
  const response = await http.put<Product>(`/products/${productId}`, data)
  return response.data
}

// Archive（归档）：传入产品 ID 和当前版本号。
// 请求体只有 version，不允许客户端任意指定状态。
export async function archiveProduct(productId: string, version: number): Promise<Product> {
  const response = await http.post<Product>(`/products/${productId}/archive`, { version })
  return response.data
}