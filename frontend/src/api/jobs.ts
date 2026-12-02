import { http } from './http'
import type { JobRead } from '../types/job'

// 根据文档版本查询解析任务。
export async function getParseJobForVersion(workspaceId: string, versionId: string): Promise<JobRead> {
  const response = await http.get<JobRead>(
    `/workspaces/${encodeURIComponent(workspaceId)}/jobs/by-version/${encodeURIComponent(versionId)}`,
  )
  return response.data
}

// 请求重新执行失败任务；统一请求工具自动附带 CSRF Token。
export async function retryParseJob(workspaceId: string, jobId: string): Promise<JobRead> {
  const response = await http.post<JobRead>(
    `/workspaces/${encodeURIComponent(workspaceId)}/jobs/${encodeURIComponent(jobId)}/retry`,
  )
  return response.data
}

// 查询当前版本的索引任务。
export async function getIndexJobForVersion(workspaceId: string, versionId: string): Promise<JobRead> {
  const path = `/workspaces/${encodeURIComponent(workspaceId)}/jobs/by-version/${encodeURIComponent(versionId)}/index`
  const response = await http.get<JobRead>(path)
  return response.data
}

// 重试失败索引，统一请求工具负责附带 CSRF。
export async function retryIndexJob(workspaceId: string, jobId: string): Promise<JobRead> {
  const path = `/workspaces/${encodeURIComponent(workspaceId)}/jobs/${encodeURIComponent(jobId)}/retry-index`
  const response = await http.post<JobRead>(path)
  return response.data
}
