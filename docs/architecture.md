# ProductDesk 架构与工程边界

2026-12-02 当前实现入口。旧路径与旧阶段描述保留在 Git 历史，不再作为开发依据。

## 模块化单体

`backend/app/modules` 按业务划分 auth、workspaces、products、knowledge、rag、agent、conversations、tickets、platform。复杂模块按 api/models/schemas/repositories/services 分层；单一职责模块可以使用同名文件，不为目录一致性增加转发层。

- API：解析与验证 HTTP 参数，使用公共认证/CSRF 依赖，转换响应；不自行决定提交。
- Service：权限、状态转换与事务。业务写入和成功审计同事务，外部队列投递在提交后执行；投递失败由持久任务记录补偿。
- Repository：受空间等条件限制的数据访问，不自行 commit。ORM 模型通过 db/model_registry.py 统一注册。
- core/common/integrations/jobs/db：分别负责配置、共享 HTTP 规则、外部适配、任务执行设施和数据库生命周期。

## 检索边界

`knowledge/services/retrieval.py` 管理空间/知识库/产品授权、有效版本集合、父正文回查和来源预算。网络检索不占用 SQL 事务；检索结束后再次检查权限，生成结束后检查来源编号与版本配对。

`rag/vector_store.py` 管理 Milvus 客户端、dense+BM25/RRF、服务端过滤和候选解析。`search_parent_ids` 返回允许范围内、有序去重的 UUID；自有连接始终关闭，借入连接由调用者释放。业务层不再解包 LangChain Document 或操作 Milvus client。检索策略与 HTTP 合同不变，未宣称召回率提升。

其他 RAG 文件分别负责解析、切分、向量与回答适配，复用官方库，不另造检索框架。`prompts.toml` 是提示词正文入口；模型配置和策略边界见 prompt-engineering.md 与 model-configuration-development.md。

## 对话、审批与事实源

- conversations/messages：用户可见历史与回答状态；两种模式共用持久对话入口。
- LangGraph checkpointer：恢复图状态，不代表访问权限。
- agent_runs：绑定用户/空间/会话、草稿版本、截止时间及执行状态。
- ticket_drafts/tickets：草稿与正式工单的业务事实；确认在当前权限、有效资料和版本检查后提交。

删除未被页面使用的 `/agent/ask`、`/agent/ask/stream` 与旧 create_product_agent 工厂；保留审批 API。同步脚本使用当前 routed graph 和真实草稿链路，旧测试不继续验证退役实现。

## 前端

Vue 页面负责路由范围与状态协调，api 管理 HTTP/SSE 合同，composables 管理可复用状态，components 负责具体交互。聊天 Markdown 和引用渲染独立到 utils/chatMarkdown.ts；HTML 关闭，只有服务端返回的引用编号可点击。资料预览仍使用 DOMPurify，不能删除这个实际安全依赖。

公共视觉只有一套：base.css、forms.css、tables.css；图标 AppIcon，页边距 AppContent，手机按触控列表组织。约束以 frontend-constraints.md 为准，不把重构变成重新设计已确认的业务界面。

## 验证与发布

pytest 默认收集明确的离线清单，直接识别已有 unittest 行为测试，加上参数化边界测试；不以一条子进程返回成功冒充多个行为断言。真实 PostgreSQL/Redis 使用独立 integration 目录和显式开关；供应商调用不放入默认测试。

CI 锁文件安装、Ruff/Prettier、类型/构建、离线回归、隔离数据库迁移和集成检查分层。备份、恢复、升级和故障验收见 operations-runbook.md。用户数据与测试产物不作为源码；Git 提交记录实际交付批次，不伪造历史进度。
