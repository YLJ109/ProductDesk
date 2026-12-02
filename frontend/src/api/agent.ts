import { http } from './http'
import type { AgentRun } from '../types/agent'
import type { TicketReceipt } from './tickets'

function approvalPath(workspaceId: string, baseId: string, conversationId: string): string {
  return `/workspaces/${encodeURIComponent(workspaceId)}/knowledge-bases/${encodeURIComponent(baseId)}/agent/conversations/${encodeURIComponent(conversationId)}`
}

// 草稿由服务端从已保存消息读取，浏览器只提交请求编号。
export async function prepareApproval(
  workspaceId: string,
  baseId: string,
  conversationId: string,
  requestId: string,
  signal: AbortSignal,
) {
  return (
    await http.post<AgentRun>(
      `${approvalPath(workspaceId, baseId, conversationId)}/approval`,
      { request_id: requestId },
      { signal },
    )
  ).data
}

// 确认与取消共用恢复入口，重试复用原执行。
export async function resumeApproval(
  workspaceId: string,
  baseId: string,
  conversationId: string,
  run: AgentRun,
  decision: 'confirm' | 'cancel',
  signal: AbortSignal,
) {
  return (
    await http.post<{ run: AgentRun; ticket: TicketReceipt | null }>(
      `${approvalPath(workspaceId, baseId, conversationId)}/runs/${encodeURIComponent(run.id)}/resume`,
      { decision, draft_version: run.draft_version },
      { signal },
    )
  ).data
}
