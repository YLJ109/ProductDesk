export type KnowledgeBaseVisibility = 'workspace' | 'managers'

export interface KnowledgeBaseCreate {
  name: string
  visibility: KnowledgeBaseVisibility
}

export interface KnowledgeBase {
  id: string
  workspace_id: string
  name: string
  visibility: KnowledgeBaseVisibility
  created_at: string
  updated_at: string
}

export interface KnowledgeBaseSearchRequest {
  query: string // 用户问题
  top_k?: number // 子片段召回数量，默认 5
}

export interface KnowledgeBaseSearchHit {
  id: string // 父片段编号
  version_id: string // 文档版本编号
  title: string
  content: string
}

export interface KnowledgeBaseAnswerSource extends KnowledgeBaseSearchHit {
  number: number // 对应回答中的 [1]、[2]
}

export interface KnowledgeBaseAnswerResponse {
  answer: string
  sources: KnowledgeBaseAnswerSource[]
}
