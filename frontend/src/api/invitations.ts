import { http } from './http' // 共用请求实例，自动处理 CSRF
import type { Invitation, InvitationCreate } from '../types/invitation'

// 发送邀请：workspaceId 是目标空间，data 是受邀邮箱和角色。
export async function sendInvitation(workspaceId: string, data: InvitationCreate): Promise<Invitation> {
  const response = await http.post<Invitation>(
    `/workspaces/${encodeURIComponent(workspaceId)}/members`,
    data,
    { timeout: 30_000 }, // 等待邮件投递，超时时间为 30 秒
  )

  return response.data // 只返回后端 JSON，不返回整个 Axios 响应
}

// 接受邀请：只传邀请凭证，用户身份由登录 Cookie 确定。
export async function acceptInvitation(token: string): Promise<Invitation> {
  const response = await http.post<Invitation>(
    `/invitations/${encodeURIComponent(token)}/accept`,
  )

  return response.data
}