import { http } from './http'
import type { Workspace, WorkspaceCreate, WorkspaceMember, WorkspaceMemberRoleUpdate } from '../types/workspace'

// 查询当前登录用户加入的空间，不传用户编号。
export async function listWorkspaces(): Promise<Workspace[]> {
  const response = await http.get<Workspace[]>('/workspaces')
  return response.data
}

// 创建空间，所有者由后端根据登录身份确定。
export async function createWorkspace(data: WorkspaceCreate): Promise<Workspace> {
  const response = await http.post<Workspace>('/workspaces', data)
  return response.data
}

// 查询指定空间的成员列表。
export async function listWorkspaceMembers(workspaceId: string): Promise<WorkspaceMember[]> {
  const response = await http.get<WorkspaceMember[]>(`/workspaces/${encodeURIComponent(workspaceId)}/members`)

  return response.data // 取出后端返回的成员数组
}

// 修改指定成员的角色。
export async function updateWorkspaceMemberRole(
  workspaceId: string,
  userId: string,
  data: WorkspaceMemberRoleUpdate,
): Promise<WorkspaceMember> {
  const response = await http.patch<WorkspaceMember>(
    `/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
    data, // 请求体，例如 { role: 'admin' }
  )

  return response.data // 返回修改后的成员信息
}

// 移除指定成员，成功时没有响应正文。
export async function removeWorkspaceMember(workspaceId: string, userId: string): Promise<void> {
  await http.delete(`/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`)
}

export async function renameWorkspace(id: string, name: string) {
  return (await http.patch(`/workspaces/${encodeURIComponent(id)}`, { name })).data
}
export async function deleteWorkspace(id: string) {
  await http.delete(`/workspaces/${encodeURIComponent(id)}`)
}

export interface ManagedInvitation {
  id: string
  email: string
  role: 'admin' | 'member'
  accepted_at: string | null
  revoked_at: string | null
  expires_at: string
  created_at: string
}
export async function listInvitations(id: string, page = 1, q = '') {
  return (
    await http.get<{ items: ManagedInvitation[]; total: number }>(`/workspaces/${encodeURIComponent(id)}/invitations`, {
      params: { page, page_size: 20, q: q || undefined },
    })
  ).data
}
export async function revokeInvitation(id: string, invitationId: string) {
  return (
    await http.post(`/workspaces/${encodeURIComponent(id)}/invitations/${encodeURIComponent(invitationId)}/revoke`)
  ).data
}
export async function resendInvitation(id: string, invitationId: string) {
  return (
    await http.post(`/workspaces/${encodeURIComponent(id)}/invitations/${encodeURIComponent(invitationId)}/resend`)
  ).data
}
export async function leaveWorkspace(id: string) {
  await http.post(`/workspaces/${encodeURIComponent(id)}/leave`)
}
export async function transferWorkspace(id: string, userId: string) {
  return (await http.post(`/workspaces/${encodeURIComponent(id)}/transfer`, { target_user_id: userId })).data
}

export interface ModelUsageGroup {
  provider: string
  model: string
  calls: number
  failed_calls: number
  stopped_calls: number
  known_usage_calls: number
  reported_total_tokens: number | null
  total_duration_ms: number
}
export interface WorkspaceUsage {
  workspace_id: string
  start_at: string
  end_at: string
  groups: ModelUsageGroup[]
}
export async function getWorkspaceUsage(workspaceId: string, days: number) {
  const end = new Date()
  const start = new Date(end.getTime() - days * 86400000)
  return (
    await http.get<WorkspaceUsage>(`/workspaces/${encodeURIComponent(workspaceId)}/usage`, {
      params: { start_at: start.toISOString(), end_at: end.toISOString() },
    })
  ).data
}
