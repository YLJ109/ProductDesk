
export type ProductStatus = 'active' | 'archived'

export interface Product {
    id:string
    sku:string
    name:string
    description:string | null
    status: ProductStatus
    version:number
    created_at: string
    updated_at: string
}

export interface ProductListResponse {
  // items（列表条目）：名称必须与后端 JSON 字段一致。
  items: Product[]
  total: number
  page: number
  page_size: number
}

export interface ProductListParams {
    page?: number
    page_size?: number
    status?: ProductStatus
}

