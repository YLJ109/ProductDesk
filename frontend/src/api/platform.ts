import { http } from './http'

export interface PlatformUser {
  id: string
  email: string
  status: 'active' | 'disabled'
  is_platform_admin: boolean
  session_version: number
}
export async function listPlatformUsers(page: number, q = '', status = '') {
  return (
    await http.get<{ items: PlatformUser[]; total: number }>('/platform/users', {
      params: { page, page_size: 20, q: q || undefined, status: status || undefined },
    })
  ).data
}
export async function setPlatformUserStatus(user: PlatformUser, reason: string) {
  return (
    await http.patch<PlatformUser>(`/platform/users/${encodeURIComponent(user.id)}/status`, {
      status: user.status === 'active' ? 'disabled' : 'active',
      expected_version: user.session_version,
      reason,
    })
  ).data
}

export interface PlatformWorkspace {
  id: string
  name: string
  owner_id: string
  status: string
  created_at: string
}
export type PlatformTaskKind = 'document' | 'agent'
export interface PlatformTask {
  id: string
  workspace_id: string
  status: string
  created_at: string
  updated_at: string
}
export async function listPlatformWorkspaces(page: number, q = '', status = '') {
  return (
    await http.get<{ items: PlatformWorkspace[]; total: number }>('/platform/workspaces', {
      params: { page, page_size: 20, q: q || undefined, status: status || undefined },
    })
  ).data
}
export async function listPlatformTasks(kind: PlatformTaskKind, page: number, q = '', status = '') {
  return (
    await http.get<{ kind: PlatformTaskKind; items: PlatformTask[]; total: number }>('/platform/tasks', {
      params: { kind, page, page_size: 20, q: q || undefined, status: status || undefined },
    })
  ).data
}

export interface PlatformAudit {
  id: string
  actor_id: string | null
  target_user_id: string
  action: string
  reason: string
  created_at: string
}
export async function listPlatformAudits(page: number, q = '', status = '') {
  return (
    await http.get<{ items: PlatformAudit[]; total: number }>('/platform/audits', {
      params: { page, page_size: 20, q: q || undefined, status: status || undefined },
    })
  ).data
}

export type ModelProvider = 'bailian' | 'ollama'
export interface ModelConnection {
  base_url: string
  model: string
  timeout_seconds: number
  max_tokens: number
  stream_usage: boolean
  has_api_key: boolean
}
export interface ModelConfiguration {
  version: number
  active_provider: ModelProvider
  cloud: ModelConnection
  local: ModelConnection
  allowed_hosts: string[]
  source: 'environment' | 'database'
}
export interface ModelConnectionWrite extends Omit<ModelConnection, 'has_api_key'> {
  api_key: string | null
  clear_api_key: boolean
}
export interface ModelConfigurationWrite {
  expected_version: number
  active_provider: ModelProvider
  cloud: ModelConnectionWrite
  local: ModelConnectionWrite
  reason: string
}
export async function getModelConfiguration() {
  return (await http.get<ModelConfiguration>('/platform/model-config')).data
}
export async function saveModelConfiguration(payload: ModelConfigurationWrite) {
  return (await http.put<ModelConfiguration>('/platform/model-config', payload)).data
}
export async function testModelConnection(provider: ModelProvider, connection: ModelConnectionWrite) {
  return (
    await http.post<{ ok: boolean; duration_ms: number; message: string }>(
      '/platform/model-config/test',
      { provider, connection },
      { timeout: 15000 },
    )
  ).data
}
