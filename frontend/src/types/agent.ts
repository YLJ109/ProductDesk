// UUID 在 JSON 中以字符串传输。
export interface TicketDraft {
  id?: string // 旧响应没有保存回执时，不显示“已保存”。
  version?: number
  expires_at?: string
  status: 'draft'
  product_id: string
  product_name: string
  product_sku: string
  subject: string
  description: string
  evidence_ids: string[]
}

export interface AgentResponse {
  answer: string
  draft: TicketDraft | null
}

// 执行状态以服务端记录为准，刷新后按消息请求编号找回。
export interface AgentRun {
  id: string
  conversation_id: string
  request_id: string
  status: 'pending' | 'running' | 'waiting' | 'completed' | 'failed' | 'cancelled' | 'expired'
  ticket_draft_id: string | null
  draft_version: number | null
}
