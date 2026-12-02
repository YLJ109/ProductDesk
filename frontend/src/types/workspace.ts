// 创建空间时，前端只提交名称。
export interface WorkspaceCreate {
  name: string
}

// 后端返回的空间信息。
export interface Workspace {
  id: string // 空间编号，UUID 在 JSON 中是字符串
  name: string // 空间名称
  current_role?: WorkspaceRole | null
  owner_id: string // 所有者的用户编号
  status: 'active' | 'archived' // 启用或归档
  created_at: string // 创建时间，接口返回日期字符串
  updated_at: string // 更新时间
}

// 空间成员角色：所有者、管理员、普通成员。
export type WorkspaceRole = 'owner' | 'admin' | 'member'

// 后端返回的成员信息。
export interface WorkspaceMember {
  user_id: string // 用户编号
  email: string // 用户邮箱
  role: WorkspaceRole // 用户在当前空间里的角色
  created_at: string // 加入空间的时间
}

// 修改角色时提交的数据，不允许授予所有者角色。
export interface WorkspaceMemberRoleUpdate {
  role: 'admin' | 'member' // 只能设为管理员或普通成员
}
