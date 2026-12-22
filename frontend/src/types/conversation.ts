import type { AgentRun, TicketDraft } from './agent'
import type { KnowledgeBaseAnswerSource } from './knowledgeBase'

export interface HistoricalDraft extends Omit<TicketDraft, 'status' | 'evidence_ids'> {
  status: 'pending' | 'confirmed' | 'cancelled'
  ticket_id?: string | null
}

export interface Conversation {
  product_id?: string | null
  id: string
  workspace_id: string
  knowledge_base_id: string
  mode: 'knowledge' | 'agent'
  title: string
  created_at: string
  updated_at: string
}

export interface StoredMessage {
  execution_trace?: ExecutionTrace
  references?: KnowledgeBaseAnswerSource[]
  unavailable_sources?: number
  draft?: HistoricalDraft | null
  id: string
  request_id: string
  position: number
  role: 'user' | 'assistant'
  content: string
  status: 'generating' | 'completed' | 'stopped' | 'failed'
  created_at: string
  updated_at: string
}

export interface ConversationTurn {
  created: boolean
  mode: 'knowledge' | 'agent'
  user_message: StoredMessage
  assistant_message: StoredMessage
}

export interface ExecutionTrace {
  steps: {
    sequence: number
    kind: 'routing' | 'model' | 'tool' | 'rewrite' | 'retrieval' | 'validation'
    status: 'completed' | 'failed' | 'stopped'
    duration_ms: number
  }[]
  total_duration_ms: number | null
}

export interface ChatViewState {
  draft: string
  scrollTop: number
  atBottom: boolean
}
export interface ChatMessage {
  executionTrace?: ExecutionTrace
  createdAt?: string
  requestId?: string
  run?: AgentRun
  role: 'user' | 'assistant'
  text: string
  progress?: string
  state?: 'pending' | 'done' | 'stopped' | 'error'
  error?: string
  sources?: KnowledgeBaseAnswerSource[]
  unavailableSources?: number
  draft?: TicketDraft | HistoricalDraft | null
}
