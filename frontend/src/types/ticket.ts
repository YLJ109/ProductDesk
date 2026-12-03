export interface TicketReceipt {
  id: string
  source_draft_id: string
  subject: string
  status: 'open' | 'processing' | 'closed'
  created_at: string
}

export interface ManagedTicket extends TicketReceipt {
  workspace_id: string
  knowledge_base_id: string
  created_by: string
  product_id: string
  description: string
  customer_reference?: string | null
  priority?: 'low' | 'normal' | 'high' | 'urgent'
  due_at?: string | null
  assigned_to: string | null
  version: number
  resolution_note: string | null
  updated_at: string
  assignee_label: string
  activities_next_cursor: string | null
  activities: TicketActivity[]
}

export interface TicketActivity {
  id: string
  actor_id: string
  actor_label: string
  status: string
  note: string
  created_at: string
}
