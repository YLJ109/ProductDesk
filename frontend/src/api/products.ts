import { http } from './http'
import type { Product, ProductCreate, ProductUpdate, ProductListParams, ProductListResponse } from '../types/product'

export async function listProducts(params: ProductListParams = {}): Promise<ProductListResponse> {
  const response = await http.get<ProductListResponse>('/products', { params })

  return response.data
}

export async function createProduct(data: ProductCreate): Promise<Product> {
  const response = await http.post<Product>('/products', data)
  return response.data
}

export async function updateProduct(productId: string, data: ProductUpdate): Promise<Product> {
  const response = await http.put<Product>(`/products/${productId}`, data)
  return response.data
}

export async function archiveProduct(productId: string, version: number): Promise<Product> {
  const response = await http.post<Product>(`/products/${productId}/archive`, { version })
  return response.data
}
