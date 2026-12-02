import { http } from './http'

export interface TicketReceipt {
  id: string
  source_draft_id: string
  subject: string
  status: 'open' | 'processing' | 'closed'
  created_at: string
}

function draftPath(workspaceId: string, baseId: string, draftId: string): string {
  return `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(baseId)}/ticket-drafts/${encodeURIComponent(draftId)}`
}

export async function confirmDraft(workspaceId: string, baseId: string, draftId: string, version: number) {
  return (await http.post<TicketReceipt>(`${draftPath(workspaceId, baseId, draftId)}/confirm`, { version })).data
}

export async function cancelDraft(workspaceId: string, baseId: string, draftId: string, version: number) {
  return (
    await http.post<{ id: string; version: number; status: 'cancelled' }>(
      `${draftPath(workspaceId, baseId, draftId)}/cancel`,
      { version },
    )
  ).data
}

export interface ManagedTicket extends TicketReceipt {
  workspace_id: string
  knowledge_base_id: string
  created_by: string
  product_id: string
  description: string
  assigned_to: string | null
  version: number
  resolution_note: string | null
  updated_at: string
  activities: { id: string; actor_id: string; status: string; note: string; created_at: string }[]
}
export async function listTickets(workspaceId: string, page: number, status: string) {
  return (
    await http.get<{ items: ManagedTicket[]; total: number }>(
      `/workspaces/${encodeURIComponent(workspaceId)}/tickets`,
      { params: { page, page_size: 20, status: status || undefined } },
    )
  ).data
}
export async function readTicket(workspaceId: string, id: string) {
  return (
    await http.get<ManagedTicket>(`/workspaces/${encodeURIComponent(workspaceId)}/tickets/${encodeURIComponent(id)}`)
  ).data
}
export async function updateTicket(
  workspaceId: string,
  id: string,
  data: { version: number; subject?: string; status?: string; note?: string; assigned_to?: string | null },
) {
  return (
    await http.patch<ManagedTicket>(
      `/workspaces/${encodeURIComponent(workspaceId)}/tickets/${encodeURIComponent(id)}`,
      data,
    )
  ).data
}

export async function deleteTicket(workspaceId: string, id: string, version: number) {
  return http.delete(`/workspaces/${encodeURIComponent(workspaceId)}/tickets/${encodeURIComponent(id)}`, {
    params: { version },
  })
}
