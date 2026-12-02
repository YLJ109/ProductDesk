export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface JobRead {
  id: string // 任务编号
  workspace_id: string // 所属空间编号
  document_version_id: string // 关联文档版本编号
  type: string // 任务类型
  status: JobStatus // 排队、执行中、成功或失败
  attempt: number // 已开始执行的次数
  progress: number // 进度，范围 0～100
  error_code: string | null // 错误标识，没有错误时为空
  created_at: string // 创建时间
  updated_at: string // 最后更新时间
}
