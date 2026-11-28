
export type KnowledgeBaseVisibility = "workspace" | "managers"

export interface KnowledgeBaseCreate{
    name:string
    visibility:KnowledgeBaseVisibility
}

export interface KnowledgeBase {
    id:string
    workspace_id:string
    name:string
    visibility:KnowledgeBaseVisibility
    created_at:string
    updated_at:string
}

