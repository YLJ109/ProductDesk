// 创建空间时，前端只提交名称。
export interface WorkspaceCreate {
  name: string
}

// 后端返回的空间信息。
export interface Workspace {
  id: string // 空间编号，UUID 在 JSON 中是字符串
  name: string // 空间名称
  owner_id: string // 所有者的用户编号
  status: 'active' | 'archived' // 启用或归档
  created_at: string // 创建时间，接口返回日期字符串
  updated_at: string // 更新时间
}