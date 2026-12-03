import type { JobRead } from './job'

// 文档版本的处理状态，与后端保持一致。
export type DocumentStatus =
  | 'uploaded' // 已上传
  | 'parsing' // 正在解析
  | 'chunking' // 正在切分
  | 'embedding' // 正在生成向量
  | 'ready' // 索引就绪
  | 'published' // 已发布
  | 'failed' // 处理失败

// 文档基本信息。
export interface DocumentItem {
  id: string // 文档编号
  workspace_id: string // 所属空间编号
  knowledge_base_id: string // 所属知识库编号
  product_id: string | null // 关联产品编号，可以为空
  display_name?: string | null
  filename: string // 原文件名
  size_bytes: number // 文件大小，单位：字节
  active_version_id: string | null // 已发布的生效版本编号
  created_at: string // 创建时间，接口返回日期字符串
  updated_at: string // 更新时间
}

// 一次文档处理的版本信息。
export interface DocumentVersion {
  id: string // 版本编号
  document_id: string // 所属文档编号
  status: DocumentStatus // 当前处理状态
  created_at: string // 版本创建时间，接口返回日期字符串
  updated_at: string // 版本最后更新时间
}

// 上传成功后的响应。
export interface DocumentUploadResponse {
  document: DocumentItem // 文档基本信息
  version: DocumentVersion // 本次创建的版本
  job: JobRead // 本次创建的解析任务；上传成功时可能仍在排队
}

// 文档分页查询结果。
export interface DocumentListResponse {
  items: DocumentItem[] // 当前页的文档数组
  total: number // 文档总数
  page: number // 当前页码
  page_size: number // 每页条数
}

// 查询列表时发送的分页参数。
export interface DocumentListParams {
  q?: string
  page?: number // 可省略，后端默认第 1 页
  page_size?: number // 可省略，后端默认每页 10 条
}

export interface ParsedBlock {
  text: string // 文本正文
  page_number: number | null // 原文页码，未知时为空
}

export interface ParsedDocument {
  parser_version: string // 解析器及适配版本
  blocks: ParsedBlock[] // 按原文顺序排列的文本块
}

export interface DocumentPreviewResponse {
  document_id: string // 文档编号
  version_id: string // 当前预览版本编号
  display_name?: string | null
  filename: string // 原文件名
  content: ParsedDocument // 解析结果
}
