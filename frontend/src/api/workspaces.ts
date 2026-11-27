import { http } from './http'
import type { Workspace, WorkspaceCreate } from '../types/workspace'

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