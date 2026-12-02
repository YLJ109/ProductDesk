# P1—P6 开源对照与代码审查

> 后续实施：用户已授权助手直接修改P1—P6，本文列出的Agent生成器、索引补投/超时及孤儿向量风险已按 [重构结果](p1-p6-refactor-results.md) 处理；异常响应已去除Python函数名依赖。本文保留重构前证据，不代表问题仍全部存在。

日期：2026-11-30。范围：本地主要业务路径与架构抽查，不是全文件安全审计或生产验收。只修改本文和开发状态记录，不改业务代码、依赖、数据库或用户数据。

## 结论

P1—P3 保留现有业务与分层，局部整理；P4 保留短事务、任务领取和执行轮次，补齐恢复；P5 重写共享 RAG 执行层，保留数据模型及权限规则；P6 按已确认方案使用 create_agent 重写 Agent，保留对话和售后确认业务。不能因重写 AI 部分而推倒登录、空间、数据库迁移。

## 对照依据

1. FastAPI 官方全栈模板 items.py：简单 CRUD 可以直接写路由；这不是所有系统都应取消 Service/Repository 的证据。本项目加入空间、并发版本和多步事务，当前业务分层有理由。
   https://github.com/fastapi/full-stack-fastapi-template/blob/master/backend/app/api/routes/items.py
2. 同模板 deps.py：请求级 Session 和集中 CurrentUser 依赖，与本项目依赖入口方向一致。模板用 JWT，不意味着 Cookie/Redis 会话错误。
   https://github.com/fastapi/full-stack-fastapi-template/blob/master/backend/app/api/deps.py
3. Frappe sessions.py：成熟开源业务框架也维护服务端会话、缓存及凭证摘要；认证方案应由产品需求决定。
   https://github.com/frappe/frappe/blob/develop/frappe/sessions.py
4. Celery 官方任务文档：强调任务幂等、确认时机、I/O 超时及长短任务隔离。Celery 不自动把数据库提交和消息发送变成一个原子操作。
   https://docs.celeryq.dev/en/stable/userguide/tasks.html
5. Dify 父子索引处理器：同样维护父子分段、关系数据库及向量存储之间的业务关系，不是把全部逻辑交给一个 retriever 即可。
   https://github.com/langgenius/dify/blob/main/api/core/rag/index_processor/processor/parent_child_index_processor.py
6. LangChain 官方 Agent 和流式接口：新 Agent 使用 create_agent，统一模型工具循环与流事件。
   https://docs.langchain.com/oss/python/langchain/agents
   https://docs.langchain.com/oss/python/langchain/streaming
7. FastAPI 官方并发说明：同步依赖可使用 def，流式模型调用使用 async；不为形式把同步数据库调用直接放入事件循环。
   https://fastapi.tiangolo.com/async/

## 逐阶段判断

| 阶段 | 代码证据 | 判断与方向 |
| --- | --- | --- |
| P1 产品 | products/services/product.py、repositories/product.py、models/product.py | 保留。空间+SKU 唯一约束、version 条件更新、稳定分页排序、Service 管事务、Repository flush 的职责合理。没有依据要求换 ORM 或增加通用 BaseRepository。 |
| P2 认证 | auth/services/session.py、login.py、repositories/sessions.py、common/web/dependencies.py | 保留。随机 Cookie 凭证、Redis 摘要键、CSRF、账号 session_version、登录失败限制都有明确用途。自建拼图是学习实现，不据此宣称企业级抗自动化；公网部署前另评估成熟验证服务。 |
| P3 空间 | workspaces/services/workspace.py、invitation.py、models/membership.py | 保留。读写权限分开、空间范围查询、成员联合主键、邀请一次性和过期判断、成员管理统一加锁顺序合理。当前角色少，不急着加入通用权限引擎。 |
| P4 文档 | knowledge/tasks.py、services/processing.py、jobs/maintenance.py | 保留核心，先补恢复。远程解析在事务外、领取与状态变更短事务、attempt 阻止旧轮次收尾合理；索引尚未享有解析同等的恢复机制。 |
| P5 RAG | rag/chunker.py、vector_store.py、answer.py、knowledge/services/document.py | 重写共享流程。已有库的切片、BM25、RRF 保留；统一来源处理、模型选择、检索入口，补索引重试残留处理。 |
| P6 Agent/对话/售后 | agent/service.py、tools.py、conversations/streaming.py、tickets/services | 重写 Agent 编排，不重写已验证的建单事务和对话幂等规则。拆开模型事件适配与消息收尾，不能删除停止保存、权限和正式确认。 |

## 优先处理的实际问题

### 高：普通 Agent 已变成生成器

位置：backend/app/modules/agent/service.py:38、108、117。

run_agent 含 yield，因此返回生成器而非声明的 AgentResponse；sources 在该函数未定义。普通 /agent/ask 仍调用它。已通过 inspect.isgeneratorfunction 返回 True 复核；Ruff 报两处 F821。语法检查通过不代表接口正常。

修复：重写时统一 Agent 定义，普通接口取最终结果、流式接口适配事件，不复制循环。不要只补 sources=[] 后保留错误返回契约。

### 高：索引排队任务缺少自动补投

位置：backend/app/modules/knowledge/services/job.py 的 retry_index_job、knowledge/tasks.py 的 parse_document_task、jobs/maintenance.py:51。

索引任务提交后发送消息，发送失败可能留在 queued。retry_index_job 捕获投递错误后仍返回排队结果；维护函数只查询 Job.type == parse_document，没有索引补投。此前真实排队故障与这条缺口一致，但本轮没有制造 Redis 故障验证。

修复：复用 Job 表补投 parse/index 两种任务并保留原子领取；若后续消息种类增长再评估事务发件箱（Outbox），不一开始造复杂消息平台。

### 高：索引执行中断缺少超时恢复

位置：backend/app/modules/knowledge/tasks.py:85、services/processing.py:381、jobs/maintenance.py:18、repositories/job.py 的 list_stale_parse_jobs。

索引领取后若进程退出，普通 except 收尾不会执行；维护扫描限定解析任务，且任务配置没有给索引完整的心跳/失效恢复。可能长时间停在 running/chunking/embedding，页面失败重试也无法处理 running。

修复：为索引增加执行租约/心跳或明确最大执行时长及失效收尾，按 attempt 防止迟到完成。不能只打开 acks_late：消息重投时数据库 running 状态仍可能拒绝领取。需真实中断验收。

### 中：同版本索引重试可能残留旧向量

位置：backend/app/modules/rag/vector_store.py:60、chunker.py:84、knowledge/repositories/document.py:292。

失败重试删除父表记录，下一次生成新的 parent_id 和子向量随机 ID；正常索引路径未清理旧轮次向量。若此前写入部分成功或写入后收尾失败，旧向量仍匹配同一 version_id，可能占据 top_k，但父编号已无对应正文。这不是已经复现的数据丢失，而是有明确代码路径的恢复风险。

修复：为索引建立明确的代次/幂等写入与清理策略；重试开始前清理失效代次或使用可覆盖的确定编号。两库不能假定原子提交；保证未完成代次不参与检索，并验证部分写入故障。

### 中：异常响应依赖路由名称

位置：backend/app/common/web/exception_handlers.py:75、100。

同一异常的响应根据端点名称字符串覆盖，改函数名或复用异常时容易改变行为。当前不据此声称已发生鉴权绕过。

修复：先固定业务错误码和响应模型，按业务异常类型映射；有必要区别的业务失败使用明确异常。保留兼容响应，不在本次 AI 重写中顺带改前端全部错误协议。

### 中：开发状态存在冲突

docs/development-plan.md 原将 P6—P9 一起标为未开始，但 P6 已有大量实现；p6-implementation-plan.md 混有多轮“最新状态”。容易造成重复教学和覆盖有效代码。

修复：当前状态只维护一处，历史记录明确作为历史，重写进度与原功能验收分开。不得继续用未经逐项核对的百分比作为验收。

## 不需要为了企业级增加的东西

- 不要求全量 async、微服务、通用仓储基类或依赖注入容器。
- 不因模板使用 JWT 就替换当前会话；不为三种角色引入完整权限平台。
- 不把所有异常、模型客户端和业务工具塞进 common；common 保留真正跨业务的基础能力。
- 不删除任务执行轮次、版本过滤、确认事务以缩短代码。
- 不自动迁移/清空数据库或 Milvus，不删除用户现有未提交修改。

## 检查边界与后续顺序

本轮执行 Ruff F 类静态检查：7 项报告，其中 2 项 sources 未定义是实际错误；模型注册文件的导入用于注册副作用，不应直接按 unused 自动删除。确认 run_agent 为生成器。未重跑 P1—P6 全套回归，未访问真实数据库、队列、云端或页面，因此不宣布全项目验证通过。

优先级：恢复任务投递与执行 → 索引幂等和残留 → 共享 RAG → Agent 官方执行器 → 真实端到端回归。P1—P3 只做有证据的局部整理，不扩大重写范围。
