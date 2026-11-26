// type（类型别名）：产品状态只能取这两个字符串。
export type ProductStatus = 'active' | 'archived'

// interface（接口）：描述产品响应的数据结构。
export interface Product {
  // 后端 UUID 序列化成 JSON 后是字符串。
  id: string
  sku: string
  name: string
  description: string | null
  status: ProductStatus
  version: number

  // JSON 中的时间是字符串，不是 JavaScript Date 对象。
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
  // ? 表示参数可以省略，省略时使用后端默认值。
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