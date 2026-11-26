import { http } from './http'
import type { Product, ProductCreate, ProductListParams, ProductListResponse } from '../types/product'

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