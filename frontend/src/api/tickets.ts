import { http } from './http'

import type { TicketReceipt, ManagedTicket, TicketActivity } from '../types/ticket'

export type { TicketReceipt, ManagedTicket } from '../types/ticket'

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

export async function listTickets(workspaceId: string, page: number, status: string, q = '') {
  return (
    await http.get<{ items: ManagedTicket[]; total: number }>(
      `/workspaces/${encodeURIComponent(workspaceId)}/tickets`,
      { params: { page, page_size: 20, status: status || undefined, q: q || undefined } },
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
  data: {
    customer_reference?: string | null
    priority?: string
    due_at?: string | null
    version: number
    subject?: string
    status?: string
    note?: string
    assigned_to?: string | null
  },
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

export async function listTicketActivities(workspaceId: string, id: string, cursor: string) {
  return (
    await http.get<{ items: TicketActivity[]; next_cursor: string | null }>(
      `/workspaces/${encodeURIComponent(workspaceId)}/tickets/${encodeURIComponent(id)}/activities`,
      { params: { cursor } },
    )
  ).data
}
