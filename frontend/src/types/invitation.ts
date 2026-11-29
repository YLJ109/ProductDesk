// 邀请只能授予管理员或普通成员，不能授予所有者。
export type InvitationRole = 'admin' | 'member'

// 发送邀请时提交的数据。
export interface InvitationCreate {
  email: string // 受邀邮箱
  role: InvitationRole // 接受邀请后获得的角色
}

// 后端返回的邀请信息。
export interface Invitation {
  id: string // 邀请记录编号
  workspace_id: string // 目标空间编号
  email: string // 受邀邮箱
  role: InvitationRole // 邀请角色
  expires_at: string // 截止时间，接口返回日期字符串
  accepted_at: string | null // 接受时间，未接受时为空
  created_at: string // 创建时间
}
