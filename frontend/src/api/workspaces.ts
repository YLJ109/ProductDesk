import { http } from './http'
import type {
  Workspace,
  WorkspaceCreate,
  WorkspaceMember,
  WorkspaceMemberRoleUpdate,
} from '../types/workspace'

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
  const response = await http.get<WorkspaceMember[]>(
    `/workspaces/${encodeURIComponent(workspaceId)}/members`,
  )

  return response.data // 取出后端返回的成员数组
}

// 修改指定成员的角色。
export async function updateWorkspaceMemberRole(workspaceId: string, userId: string, data: WorkspaceMemberRoleUpdate): Promise<WorkspaceMember> {
  const response = await http.patch<WorkspaceMember>(
    `/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
    data, // 请求体，例如 { role: 'admin' }
  )

  return response.data // 返回修改后的成员信息
}

// 移除指定成员，成功时没有响应正文。
export async function removeWorkspaceMember(workspaceId: string, userId: string): Promise<void> {
  await http.delete(
    `/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
  )
}