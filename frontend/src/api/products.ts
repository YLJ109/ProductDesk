import { http } from './http'
import type { ProductListParams, ProductListResponse } from '../types/product'

// Promise：异步成功后得到产品列表响应。
export async function listProducts(params: ProductListParams = {}): Promise<ProductListResponse> {
  // params 会被 Axios 转成 URL 查询参数。
  const response = await http.get<ProductListResponse>('/products', { params })

  // Axios 响应还包含状态码、响应头等；data 才是后端 JSON 内容。
  return response.data
}