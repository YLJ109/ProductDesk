export type ProductStatus = 'active' | 'archived'

export interface Product {
  id: string
  sku: string
  name: string
  description: string | null
  status: ProductStatus
  version: number

  created_at: string
  updated_at: string
}

export interface ProductListResponse {
  items: Product[]
  total: number
  page: number
  page_size: number
}

export interface ProductListParams {
  q?: string
  page?: number
  page_size?: number
  product_status?: ProductStatus
}

export interface ProductCreate {
  sku: string
  name: string
  description: string | null
}

export interface ProductUpdate extends ProductCreate {
  version: number
}

export interface ProductEditing {
  id: string
  version: number // 打开编辑时的版本快照
}
