# P7 学习进度

更新时间：2026-12-01。P1～P6 核心功能已验收；P7 已进入第 7 步边界收尾，持久审批主链路已实测通过。后端业务由用户手写，助手负责讲解、验证脚本和文档。

## 七步路线

| 步骤 | 交付内容 | 完成标准 | 当前状态 |
| --- | --- | --- | --- |
| 1 | 执行记录 Model、Schema、注册与迁移 | 模型/输入检查通过，真实数据库迁移及约束检查通过 | 完成：7 项检查、迁移及数据库结构核对通过 |
| 2 | 执行记录仓储与 Service | 身份绑定、请求去重、单会话单活跃执行、合法状态转换通过 | 完成本步范围：17 项模拟检查、5 组真实 PostgreSQL 检查通过 |
| 3 | 官方 PostgreSQL checkpointer | 初始化、连接生命周期、同步/异步路径与持久读写通过 | 完成：存储与生命周期检查通过；最终核对 main.py 仅一个应用实例与检查点生命周期 |
| 4 | 意图路由、业务节点与暂停恢复 | 闲聊/工作咨询分流、固定草稿、暂停恢复，重启可继续 | 完成本步功能：业务分流、草稿绑定及审批恢复已保存；数据库并发和跨进程恢复通过 |
| 5 | HTTP 接口及已有售后确认接入 | 每次读/恢复重新鉴权、版本/有效期检查、重复恢复不重复建单 | 完成：读取/准备/恢复及消息接线通过；HTTP 模拟权限与重复恢复检查通过 |
| 6 | Vue 执行状态、取消与超时收尾 | 显示等待/恢复/完成，刷新恢复，取消或超时后不接受迟到结果 | 本步代码已保存：页面模拟、到期 SQL 和任务注册通过；真实队列/页面验收归第 7 步 |
| 7 | 真实恢复与边界验收 | 重启恢复、并发恢复、跨用户/空间、依据失效及页面联调通过 | 主链路通过：真实页面确认/取消、数据库并发及跨进程恢复；隔离 API 实际重启通过；维护 Worker 停机积压/重启消费通过；无期限执行与完整预算仍待完成 |

## 当前批次：第 7/7 步，真实恢复与边界验收

当前：新执行期限与综合助手总时限已保存并通过本轮验收；遗留无期限记录不自动改写，独立知识问答模式及生产稳定性另列边界。维护 Worker 停机积压与重启消费已通过。隔离 API 实际重启已通过。真实确认/取消及清理已验收。以下为历史批次记录，早期“待保存”不代表当前状态；以顶部路线和末尾最新证据为准。

第 1 步已核对用户保存的模型、Schema、注册和迁移文件：7 项检查通过；Alembic heads 与 current 均为 483a922b7f4e。迁移仅新增执行记录表，数据库约束和索引已读取核对。助手未执行迁移，未验证真实并发写入。

本批在对话提供：追加两类执行异常，新增 agent/repository.py、agent/run_service.py，负责创建、读取和领取执行。保留现有 agent/service.py 的模型调用职责。助手未保存这些业务代码。

助手已创建 scripts/check_agent_run_service.py。在独立进程内存中加载拟交付代码，10 项模拟检查通过，覆盖身份范围、权限、重复请求、活跃执行冲突、模式限制、领取状态、过期及版本检查。此结果不等于用户保存后的文件或真实数据库并发已验收。

**必掌握：** 身份范围由服务端构造；事务内先锁会话再锁执行，不调用模型；同一请求返回原记录，重复领取拒绝再次执行。Repository 不提交事务，Service 管理事务。

保存后在 backend 目录运行 uv run python -X utf8 -m scripts.check_agent_run_service。该脚本是模拟检查，不调用模型或数据库。

本轮核对：用户已保存第一批，助手实际运行 10 项 Service 模拟检查通过。第二批在对话提供 mark_waiting 和 finish_run；助手仅在内存加载拟交付代码，新增 7 项状态转换模拟检查通过，脚本静态检查通过。业务源码仍由用户保存。等待时锁定同身份范围草稿，固定数据库版本与较早有效期；普通结束只允许 running 转 completed/failed，同结果重复结束无副作用，不能覆盖取消或过期。

已创建 scripts/check_agent_run_transitions.py，保存后运行对应模块。下一步核对第二批，补真实数据库并发检查；取消、过期收尾和恢复仍未接入，不把这些功能记为完成。第 2 步完成前不跳到检查点。当前没有新增 HTTP 接口，也没有接入暂停或恢复。

### 第 2 步实际验收（2026-12-01）

助手已核对用户保存的 mark_waiting、finish_run，实际运行 Service 10 项与状态转换 7 项模拟检查，全部通过。新增 scripts/check_agent_run_concurrency.py，静态检查通过，实际连接已迁移 PostgreSQL，通过 5 组检查：同请求并发返回同记录、并发领取仅一次成功、不同请求只能创建一个活跃执行、同空间其他成员无权读取、完成与失败以及重复收尾正确提交。另直接插入测试确认 uq_agent_runs_active_conversation 与 uq_agent_runs_request 两个数据库约束生效。

真实测试使用独立连接和独立 Session，创建并提交专属用户、空间、知识库和会话，finally 仅按本次 UUID 清理；本次清理成功。未调用 API、Worker、Milvus 或模型。等待草稿绑定本轮仍为模拟验证，真实暂停恢复和草稿确认联调在第 4～7 步验收。并发检查通过不代表未来恢复竞争、权限变更竞争均已解决。

可重跑：在 backend 执行 uv run python -X utf8 -m scripts.check_agent_run_concurrency --run。不加 --run 仅显示说明。

下一批：第 3 步核对官方 PostgreSQL checkpointer 依赖与安装源码，再提供初始化及连接生命周期代码。当前未安装新依赖，未保存检查点业务代码；第 3～7 步尚未完成。

### 第 3 步存储层预演（2026-12-01）

用户报告第 2 步重跑通过。助手核对官方 PostgresSaver/AsyncPostgresSaver 与 Psycopg 文档，以及临时安装的 langgraph-checkpoint-postgres 3.2.1、psycopg-pool 3.3.3 源码。拟交付 app/db/checkpoints.py 复用 Settings，通过 make_conninfo 安全构造连接信息，同步和异步上下文分别管理官方连接池；使用独立 agent_checkpoints schema，避免默认业务 Alembic 自动比较误删官方表。

助手已创建 scripts/setup_agent_checkpoints.py、scripts/check_agent_checkpoints.py，静态检查通过。业务模块仅在独立进程内存中加载预演，没有保存该业务文件，也没有修改项目依赖/锁文件。实际初始化了 PostgreSQL 的 agent_checkpoints schema 及官方表；真实同步写入、关闭重开异步读写、同步重开读回共 3 组检查通过，池关闭及不同 thread_id 隔离通过。本次专属测试线程已删除，官方表保留；无业务执行或模型调用。

Windows 的异步脚本通过 asyncio.Runner 使用 SelectorEventLoop，API 的事件循环与 lifespan 尚未接入，不能据此宣称现有 API 已支持持久恢复。图业务仍未开发；checkpointer 存储成功不等于运行权限或审批已验收。

本批教学源码直接在对话给出。用户下一步安装锁定依赖、保存 checkpoints.py，运行 setup_agent_checkpoints 和 check_agent_checkpoints，再接 API lifespan。不得在每次请求自动执行 setup。
### 学习项目对照与简化方向（2026-12-01）

用户指出业务节点缺失和教学复杂度过高。助手只读对照 G:/LearnProjects/LangGraphLerning 的 agents/orchestrator.py、intent_router.py、schemas.py、infra/checkpointer.py 和 main.py，并检查 ProductDesk agent/service.py。现有 ProductDesk 是官方 create_agent 的模型/工具循环，没有显式闲聊、产品咨询、知识检索、售后等业务路由节点；已有业务工具不等于已有业务节点。上一批 checkpoints.py 尚未保存，未宣称已接入。

后续调整：先给出易理解的业务主图，再接存储和恢复；显式意图路由分流闲聊、产品咨询、知识问答、售后草稿与追问澄清，沿用已有查询和售后服务，不复制业务实现。优先一个 graph.py 集中主图与少量节点，现有 schemas.py 存路由结构，不按每个节点另建一堆文件。图路由不代替鉴权；模型生成的分类不能决定空间身份或绕过确认。

检查点继续直接使用官方 AsyncPostgresSaver；API 初版只教学异步生产路径，同步工具是否保留按初始化与验证脚本实际需要确定，不能先删依赖它们的接口。独立 schema 与初始化脚本保留。现有同步/异步双路径教学代码暂停要求用户复制，不把存储预演当新方案已实现。

参考项目同样使用 langgraph.checkpoint.postgres.aio 导入，并不是从根命名空间直接实例化。学习项目部分节点是占位回答，不能当完整实现照搬。全局编译图可共享，但当前 ProductDesk 工具闭包绑定身份与 SourceCollector，不能直接复制参考项目的全局共享有状态 Agent。现有流事件筛选只接受 model 节点；新增节点后必须适配并验证，不允许只改图导致流式输出丢失。保持现有 messages 历史入口，不重复叠加检查点历史。

本轮仅检查和文档设计调整，未修改业务代码或承诺简化已完成。下一批先教学最小主图与路由，再完成异步检查点生命周期，并跟踪第 3、4 步交叉依赖；总路线仍为 7 步。
### 最小业务主图教学批次（2026-12-01）

本批属于第 3 步调整期间提前准备的第 4 步业务主图基础，不代表第 3 步已完成。核对发现用户已在 pyproject.toml 保存 langgraph-checkpoint-postgres==3.2.1、psycopg-pool==3.3.3；API 生命周期仍未接入。

对话提供两个代码点：schemas.py 追加 AgentIntent、AgentRoute；新增 agent/graph.py，包含 MessagesState 扩展、结构化异步路由、闲聊与澄清节点及主图连接。产品/知识/售后处理函数由调用方明确传入，缺失时直接拒绝组装，不以占位回答冒充完成。现有 agent/service.py 和 HTTP 入口不替换；下一批接真实业务处理器，再接流事件和持久化。

助手创建 scripts/check_agent_business_graph.py。拟交付源码仅在独立进程内存加载，实际执行 LangGraph，模型和业务节点模拟；7 项检查通过，脚本静态检查通过。覆盖闲聊无业务调用、三种业务路由、澄清、历史只传一份、缺失处理器拒绝、无效分类拒绝和分类错误传播。不代表真实模型分类准确率、数据库权限、持久恢复或页面输出已通过。业务文件待用户手写保存；源码直接在对话提供。

保存后运行 uv run python -X utf8 -m scripts.check_agent_business_graph。下一批检查实际保存代码并接入现有产品、RAG、草稿能力；仍维护原有身份范围和来源编号，不全局共享绑定身份的工具闭包。
### 业务节点接线与保存问题（2026-12-01）

检查用户保存版本发现两项问题：graph.py 的 router_node 错用 CHAT_PROMPT；agent/exceptions.py 仅保留两个 AgentRun 异常，丢失 AgentError、AgentLimitError、AgentUnavailableError，导致现有 service.py 导入失败。原主图模拟测试未检查系统提示词，首次 7 项通过不能证明模型收到正确指令；已增强历史测试检查 ROUTER_PROMPT，实际复现失败。当前文件未修正，不能记录实际版本已通过。

本轮对话提供：恢复完整异常文件、修正路由提示词、在原 service.py 追加 create_routed_agent。产品分支只开放产品工具；知识分支复用检索与来源整理工具；售后分支组合已有产品、检索、草稿工具；使用官方 create_agent 工具循环和原调用次数限制。每次业务节点调用创建来源收集器与工具上下文，身份绑定来自服务端，不全局共享；仅返回新增消息，避免主图重复添加历史。知识分支为现有 RAG 工具的 Agent 调度，不是另造一条解析/索引流水线。

助手新增 scripts/check_agent_business_nodes.py，并增强 check_agent_business_graph.py；静态检查通过。只在内存恢复异常、修正提示词和加载拟交付函数，实际主图执行 7 项加节点接线 5 项模拟检查通过。未写业务文件，未调用真实模型、数据库检索或草稿保存。保存后须重跑，不能将预演当文件已修复。现有 run_agent/stream_agent 仍使用旧入口；尚未替换 HTTP、流事件过滤或接检查点。下一批先验收修正及节点工厂，再接流式输出；审批持久幂等和恢复尚未完成。
### 路由主图流式接入教学批次（2026-12-01）

已核对用户保存的路由提示词、完整异常及 create_routed_agent，实际运行 check_agent_business_graph 7 项、check_agent_business_nodes 5 项通过；上一轮两处保存问题已修正。

本轮对话提供替换 service.stream_agent，改用 create_routed_agent。对真实安装版本预演发现：内部 Agent 使用 ainvoke 时，顶层默认消息流只收到业务节点整段结果；必须 astream 开 subgraphs=True，接收 namespace/mode/payload 三元组才能得到子模型逐段文字。仅允许 model/chitchat 的文字流，分类输出不展示；只处理顶层 updates 的来源/草稿，防止子图与父图重复发事件；固定澄清回复无模型流时从节点结果补发。

助手已更新 scripts/check_agent_stream.py，模型及工具数据离线，实际执行主图与官方子 Agent。拟交付函数仅在内存覆盖预演，8 项通过，静态检查通过：闲聊逐字、产品子图逐字、来源、草稿直接返回、提前关闭、澄清一次、路由结果隐藏、历史角色过滤。未验证真实模型、HTTP、浏览器、数据库持久恢复；不得将代码预演记为用户保存后的流式接口验收。

用户保存后运行 check_agent_stream，随后核对并做适用入口联调。普通同步 run_agent 暂时保留原工厂，新主图异步节点不能直接使用 invoke；同步入口迁移待后续单独处理。执行预算现有中间件只覆盖业务子 Agent，路由调用的总预算尚未统一，仍属于 P7 未完成事项。第 3 步生命周期、第 4 步暂停恢复尚未完成。
### 官方检查点应用生命周期（2026-12-01）

用户报告流式检查通过。助手实际重跑已保存 check_agent_stream，8 项通过；实际重跑已保存 check_agent_checkpoints，真实 PostgreSQL 同步/异步交叉读写 3 组通过，测试线程清理成功。已确认 checkpoints.py、检查点依赖均已保存，不能再标未安装。

本轮对话给出 main.py 小范围修改：顶部导入 asynccontextmanager 与 async_checkpointer，在 FastAPI 实例化前定义 lifespan，通过 app.state.checkpointer 持有官方实例，退出上下文释放池并删除状态引用；不在启动时反复 setup。启动参数指定 loop="asyncio:SelectorEventLoop"，结合本地 Uvicorn 0.54 的 get_loop_factory 源码核对，兼容当前 Windows Psycopg 异步连接。此参数只作用项目启动入口，不能声称任意 uvicorn CLI 都会自动继承。

助手创建 scripts/check_agent_lifespan.py，4 项离线检查和 --live PostgreSQL 只读集成检查均在内存注入拟交付生命周期后通过，静态检查通过。使用真实 FastAPI TestClient 生命周期而非真实监听端口；只读探测专属随机线程，不写检查点。覆盖资源复用、正常/异常退出释放、启动失败拒绝服务、启动入口事件循环配置。未修改 main.py，保存后必须重跑验收。

下一步：核对用户保存的 main.py，运行 check_agent_lifespan --live；通过后收尾第 3 步，再绑定执行记录编号进入第 4 步暂停恢复。app.state 有检查点实例不代表 stream_agent 已经使用它；目前尚未传入 checkpointer 或 thread_id，不能宣称聊天已经具备重启恢复。普通同步 run_agent 迁移和流适配进一步简化仍待处理。
### 第 3 步验收与第 4 步确认图（2026-12-01）

用户报告生命周期检查通过；助手实际运行已保存 check_agent_lifespan --live，4 项离线加真实 FastAPI TestClient/PostgreSQL 只读检查通过。main.py 还保留一个被后续覆盖的旧 FastAPI 实例，本轮指出应删除未注册 lifespan 的旧实例；未替用户删除。

本轮对话提供 schemas.py 的 AgentApprovalState（Pydantic 固定草稿 id/版本/决定）与 graph.py 的 create_approval_graph。直接用已安装 LangGraph interrupt 的 response_schema=AgentRunResume 校验恢复输入，Command(resume=...) 恢复同一线程，业务版本不一致仍由应用拒绝。此图独立验证，不默认接入现有聊天分支，不提前创建正式售后单。

助手创建 scripts/check_agent_approval.py，静态检查通过。业务代码只在内存加载预演：5 项离线检查、真实 PostgreSQL 暂停后关闭重开池恢复、再次重开池读取终态通过。测试只用随机专属检查点和合成草稿编号，不查写业务草稿；测试线程清理成功。没有执行 API/Worker 进程重启，也没有验证真实权限、草稿有效期或并发审批。

必掌握：恢复会从暂停节点开头重新执行，interrupt 前不能放非幂等建单副作用；thread_id 必须用服务端已鉴权 AgentRun.id 派生，而不是把浏览器传入编号当凭据。本批尚未实现该身份接线，不能宣称已绑定业务执行。下一批核对用户保存代码后，将已有 mark_waiting 与确认图入口绑定固定草稿和执行编号；第 5 步再接审批接口、重验权限/有效期及现有确认事务。
### 第 4 步执行与草稿绑定批次（2026-12-01）

用户要求一次可提供多个配套文件代码，继续由用户手写。助手核对已保存确认图，实际运行 check_agent_approval --live，5 项离线加真实 PostgreSQL 重开连接恢复通过。graph.py 顶部存在 Command、AgentIntent、AgentRoute 重复导入，本轮给统一顶部导入块清理，不代改。

对话交付三个文件代码点：graph.py 统一导入；run_service.py 替换 mark_waiting，允许同执行、同草稿、同版本的 waiting 重试，但拒绝换草稿、版本漂移和失效，不延长原期限；新增 agent/approval.py 的 prepare_approval，先以短事务绑定并校验真实草稿，再以数据库 AgentRun.id 派生 thread_id，检查已有检查点的一致性，仅在缺少暂停点时调用官方确认图，最后复核 SQL 绑定。同步数据库调用使用 run_in_threadpool 和独立 Session。

业务表与官方检查点分开提交，不声明跨两者原子提交。绑定先成功但检查点未创建时，相同参数重试可以补齐；已有暂停点重试不再次初始化。当前只准备等待，不处理用户 resume 决定，不执行正式建单，也未提供 HTTP 路由；并发审批与提交后补偿仍在后续范围，不以本批重试测试代替并发恢复验收。

助手创建 scripts/check_agent_approval_binding.py，静态检查通过。业务源码仅在内存替换或加载预演，5 项绑定检查、原 7 项状态转换检查均通过。真实 PostgreSQL 使用专属用户/空间/知识库/会话/产品/草稿与执行记录，验证 SQL 已提交而检查点缺失的补齐、重开池相同检查点复用、真实草稿版本变更拒绝。专属业务记录与检查点均清理，未创建售后单或调用模型。业务源码待用户保存后重跑。

保存验收：check_agent_run_transitions 与 check_agent_approval_binding --live。下一批检查保存文件后补恢复前校验及现有确认事务联动，再接第 5 步 HTTP 入口；不在聊天流里自动调用尚未接线的函数。
### 第 4 步业务审批事务与检查点补齐（2026-12-01）

用户报告上批通过；助手实际运行已保存 check_agent_approval_binding --live，5 项离线及真实 PostgreSQL 绑定/缺失补齐/重开复用/版本变更拒绝通过，专属数据已清理。

本批对话提供四个配套文件代码点：schemas.py 添加 AgentApprovalResult；售后 confirmation.py 为确认/取消增加 manage_transaction=True 显式选项，False 时要求已有事务并用标准库 nullcontext 参与外层事务，默认入口保持自管事务；run_service.py 增加 resolve_approval，以统一锁顺序在同一事务提交草稿、售后单及执行终态；approval.py 增加 resume_approval，先鉴权检查固定暂停点，再调用幂等业务事务，最后官方 Command(resume=...) 同步检查点。

业务执行 completed/cancelled 是已接受决定的事实源。业务提交成功而检查点恢复失败时，同决定重试复用已有售后单并补齐图状态；相反决定拒绝。检查点不执行建单副作用，也不宣称与业务事务原子提交。首次等待超时拒绝；已经成功的重复确认仍可在原有效期之后返回原单据，不能因此再次建单。权限、产品及资料检查复用原售后服务。

助手创建 scripts/check_agent_approval_resolution.py，静态检查通过。拟交付业务代码仅在内存加载预演；4 项审批离线、5 项原售后回归通过。真实 PostgreSQL 6 组通过：同时确认同单；确认取消竞争仅一决定并与检查点一致；事务内失败回滚三类数据；业务提交后检查点故障重试无重复；其他成员不能恢复；成功记录过期后重试返回原单。使用实际独立 Session 及 async gather；同步起跑不保证每次均发生锁等待，不能当性能/压力测试。专属票据、草稿、执行、用户空间等测试数据及检查点清理成功，未调用模型。

本轮未保存四个业务文件，未提供 HTTP 路由。用户保存后运行 check_ticket_confirmation 与 check_agent_approval_resolution --live；第 4 步尚待实际文件验收和后续主链路接线。下一批验收后进入第 5 步 HTTP 接口，连接已有聊天草稿与执行记录，不能宣称页面已经走持久审批。取消/超时全链路与重启页面仍在第 6～7 步。
### 第 5 步 HTTP 第一批（2026-12-01）

助手实际运行用户已保存 check_agent_approval_resolution --live，4 项离线及 6 组真实 PostgreSQL 审批、竞争、事务回滚、检查点故障补齐、所有权和重试检查通过，专属数据已清理。本轮只开启 HTTP 读取/恢复入口，不开放任意领取执行或浏览器指定草稿的准备入口。

对话提供三文件配套修改：common/web/dependencies.py 添加官方 AsyncPostgresSaver 的 CheckpointDep，从 app.state 获取生命周期资源，缺失返回不缓存的 503；agent/router.py 增加 GET /agent/conversations/{conversation_id}/runs/{run_id} 和 POST 同路径 /resume，使用已有 CurrentUserDep 复用登录、来源和写请求 CSRF，身份取登录用户；exception_handlers.py 添加 AgentRunNotFoundError 404、AgentRunConflictError 409 安全映射及注册，保留既有异常映射。

助手创建 scripts/check_agent_approval_api.py，静态检查通过。在内存注册拟交付依赖、端点及异常映射，FastAPI TestClient 10 项检查通过。真实认证依赖路径执行，但登录会话、数据库和审批服务均模拟；未验证真实 HTTP 登录、实际监听端口、页面或真实审批经 HTTP 入库。业务文件未代写，用户保存后运行对应脚本。

下一批核对三文件并验收，然后把已有消息中的服务端草稿关联到执行记录，流中返回 run_id，让页面有可恢复的真实执行入口。当前没有生产请求创建 P7 执行记录，不能宣称页面已使用新审批接口。普通同步 run_agent 统一迁移仍待处理；第 4～5 步主链路及第 6～7 步验收未全部完成。
### 第 5 步消息草稿接线（2026-12-01）

助手实际运行已保存 check_agent_approval_api，10 项 HTTP 模拟检查通过。本批对话给 5 个文件的配套代码：run_service.py 添加 get_or_create_message_run，按已鉴权会话与 request_id 从完成的助手消息取得草稿，锁会话后复用或创建执行，并检查草稿归属及有效期；approval.py 添加 prepare_message_approval，活动执行补齐暂停点、已完成/取消返回原执行；agent/router.py 增加仅接受 AgentRunCreate(request_id) 的准备接口；conversations/streaming.py 在消息成功保存之后发送 approval 事件，准备失败发送 approval_error 而不破坏已完成消息；conversations/router.py 将 CheckpointDep 传入消息流。

复用现有 conversation_id + request_id 关联 Message 与 AgentRun，不新增消息字段或迁移。浏览器不指定 draft_id；刷新后可用历史 Message.request_id 调用准备接口找回执行。HTTP 发送入口必须注入检查点，stream_turn 的可选 None 仅保留直接调用兼容性。流关闭在保存或准备之间时，刷新调用仍可补齐；没有承诺浏览器断开后继续后台执行。

助手新增 scripts/check_message_approval.py，并更新审批 HTTP、对话流及对话 HTTP 脚本。拟交付业务函数仅在内存加载/替换，未写入业务文件。5 项绑定、12 项审批 HTTP、11 项对话流、8 项对话 HTTP 检查及静态检查通过。新增对话 HTTP 测试初次缺少模块局部引用已修正，最终 8 项通过。

真实 PostgreSQL 验证：未完成消息不能准备；实际 start_turn/finish_turn 保存草稿消息；根据消息创建唯一执行并暂停；关闭重开池通过同 request_id 找回；历史返回的请求编号与草稿一致；确认创建正式售后单后再次准备返回同一完成执行。专属消息、执行、票据、其他测试记录及检查点已清理。测试未调用模型，也不是经浏览器或实际 HTTP 端口完成的端到端验收。

本批用户保存后运行 check_message_approval --live、check_agent_approval_api、check_conversation_stream、check_conversation_api。下一批核对实际保存结果后，前端由助手改造：接收 approval/approval_error、刷新找回执行、走新 resume 接口确认或取消。第 5 步主链路尚未保存验收，第 6～7 步及普通同步入口统一仍未完成。
## 遗留与边界

- P6 模型间歇读取超时未确定根因，继续跟踪，不记为 P7 已修复。
- 一键启动脚本已交付；Docker 模式尚未完成实际启动验收。
- P8～P9 未实施。用户已保存检查点依赖和存储文件；生命周期已保存通过，确认准备入口已绑定持久执行编号；聊天和 HTTP 审批接线尚未完成。

## 参考依据

- [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)：检查点保存图执行状态。
- [LangGraph Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)：暂停、恢复及副作用幂等约束。
- 本项目执行记录的表结构、状态和权限范围属于本项目设计，并非官方要求建立相同的业务表。















### 第 5 步实际保存验收：重复路由待修正（2026-12-01）

助手运行用户实际保存文件：check_message_approval --live 的 5 项模拟及真实 PostgreSQL 消息绑定、重开找回和确认检查通过；check_agent_approval_api 12 项通过；check_conversation_stream 11 项通过。真实测试专属数据已清理，未调用模型。

check_conversation_api 8 项中 7 项通过，检查点传递检查失败。定位 conversations/router.py 同时保留两个相同路径的 send_message，旧接口先注册，实际请求未传 checkpointer；顶部 CurrentUserDep、SessionDep 导入也重复。对话提供精确替换代码，由用户手写修正，不代改业务文件。第 5 步仍未完整通过，前端持久审批接入暂不标记实现，下一步先复验入口再进入第 6 步。

### 第 5 步复验与第 6 步前端审批接入（2026-12-01）

助手实际运行 check_conversation_api：8 项通过，重复路由警告消失。第 5 步入口修正完成。

前端 ChatPanel 保存原消息 request_id，接收 approval 与 approval_error；已完成消息不会因审批准备失败而清空。确认/取消统一调用 AgentRun resume，历史待确认草稿点击操作时按原消息编号找回执行；未自动扫描历史触发审批创建。终态历史直接显示草稿和售后单编号。请求异常保留草稿并提供刷新状态，过期草稿禁止两种操作，卸载时取消本组件请求。未修改后端业务文件。

新增 check_approval_ui，模拟 HTTP 在真实浏览器验证确认、防重复点击、按消息找回执行、CSRF、刷新已确认编号、409 冲突、刷新取消状态及取消操作。桌面和 390px 移动端截图已检查，无横向溢出。pnpm build 通过。此次 UI 测试未调用真实模型、数据库或检查点，不代表真实端到端和进程重启验收。SSE approval 回调已接线，专项浏览器事件覆盖仍待补充；运行超时收尾、同步 Agent 入口统一及第 7 步真实重启验收仍未完成。

### 第 6 步流事件验证与按需过期收尾教学（2026-12-01）

扩展 check_approval_ui：真实浏览器模拟 SSE delta/draft/approval/done，验证已有执行编号不重复准备；模拟 approval_error，确认完成正文和草稿保留，按原消息补齐后取消。历史确认、冲突、刷新与过期禁用检查继续通过。全部接口模拟，不是供应商真实分段传输或真实 HTTP/数据库验收。

发现到期活动 AgentRun 未变更状态会持续占用唯一活动执行名额。对话提供 _expire_active_run 与 create_run、get_or_create_message_run 两处接线，调用方必须先锁会话并在同一事务收尾后检查活动执行。仅收尾已有 expires_at 的到期执行；不改草稿、不删检查点、不自行提交，不处理无期限遗留执行，也未接后台定时扫描。相同 request_id 保留旧终态，不能用重试偷偷创建新执行。

新增 check_agent_run_expiry，3 项模拟检查在内存加载拟交付 helper 后通过；未写入后端业务文件，保存后仍需复验两处接线及真实数据库行为。此轮 Vue 业务文件未修改，截图由扩展浏览器脚本生成。第 6 步仍在进行，第 7 步真实重启验收未完成。

### 第 6 步过期真实验收与普通入口统一教学（2026-12-01）

用户已保存 _expire_active_run 及两处接线。助手实际运行过期模拟 3 项、消息绑定模拟 5 项及扩展 check_message_approval --live，真实 PostgreSQL 验证 create_run 和消息准备两种入口均收尾旧到期执行、唯一活动索引允许新记录、旧 request_id 重试仍返回原 expired 执行；消息绑定、检查点重开和确认仍通过，专属数据清理。

普通 /ask 仍使用 create_product_agent，而流式接口使用业务路由图。对话提供 run_agent 替换：普通同步入口通过 asyncio.run 收集现有 stream_agent 的 delta/draft，复用同一业务路由及工具限制；当前 /ask 是 def 路由，由 FastAPI 在线程池执行，不能在已有事件循环中直接调用此同步包装。未代改业务文件。新增 check_agent_entrypoints，内存预演 3 项：身份透传与文本拼接、结构化草稿、异常传播及生成器关闭。保存后待复验；旧构造器暂保留供旧测试/调用者兼容，不宣称已删除全部旧代码。

仍待：无期限执行与后台过期扫描的范围确认/实现、第 7 步独立进程重启及真实页面链路验收。模型读取超时根因未解决。

### 第 6 步统一入口实际验收与后台扫描教学（2026-12-01）

助手运行用户已保存 check_agent_entrypoints 3 项、check_agent_stream 8 项均通过。普通与流式主入口已复用 stream_agent，尚未移除旧构造器。

本批对话提供后台 expire_runs、agent/tasks.py、Settings 三项配置及 Celery imports/routes/beat 配套接线，均由用户手写，助手未修改业务文件。后台扫描按到期时间选择活动执行，先锁会话并 SKIP LOCKED，再以相同到期条件更新执行，保护终态且不删除检查点。无期限记录不推断截止时间，暂不自动过期；这不是供应商请求超时根因修复。

新增 scripts/check_agent_expiry_scan.py --live，拟交付函数仅在内存加载，真实 PostgreSQL 临时表检查通过：pending/running/waiting 到期、分批上限、重复扫描、终态/未到期/无期限保护及非法参数。临时表在当前专属连接遮蔽同名表，提交时自动移除，未修改真实业务记录。未测试 Celery 实际投递、并发锁竞争或进程重启。保存后先验收扫描函数和任务注册，再进入第 7 步真实进程重启/页面验收。


### 第 6 步实际验收与第 7 步跨进程恢复（2026-12-01）

助手运行已保存 check_agent_expiry_scan --live，通过真实 PostgreSQL 临时表扫描检查。新增 check_agent_maintenance，4 项通过：任务加载注册、维护队列路由、Beat 配置、开关关闭无数据库访问及开启透传批量参数。此检查不投递 Redis，不修改业务记录。

新增 check_agent_restart，复用消息审批专属业务夹具，将准备/恢复分别委派到新 Python 子进程。5 次独立子进程启动退出通过，包含未完成拒绝、准备暂停、另一进程找回、确认建单、再一进程读取完成执行；同时沿用旧请求和活动唯一性检查。每个子进程自己加载代码和建立检查点池，不共享父进程对象。仅父进程编排函数做代理，子进程业务审批和 PostgreSQL 为真实实现；不调用模型、不模拟审批结果。专属业务与检查点清理通过。

首次子进程编排遇到 Windows SelectorEventLoop 不支持 asyncio 子进程接口，已改为在线程内调用标准库 subprocess.run；45 秒超时仅清理该调用自己的子进程。最终验收通过。未停止用户 API/Worker，也未声称已重启完整服务。

第 6 步已保存功能验收完成，第 7 步进行中。仍待真实 Beat 投递/维护 Worker 消费及真实页面链路；无期限记录保留、旧 Agent 构造器兼容保留、模型读取超时未根治均为明确边界。顶部进度表已同步，历史日志保留。

### 第 7 步真实队列验收与页面验收脚本（2026-12-01）

新增并实际运行 check_agent_queue_live，通过真实 Beat→Redis→solo Worker→原 agent.expire_runs 任务→原 expire_runs→PostgreSQL 终态。专属 UUID 队列与 schema 中的最小表隔离数据，测试 Worker 的 SessionLocal 指向 schema_translate_map；未替换扫描逻辑。测试调度间隔为 1 秒，非生产默认 60 秒。用户既有队列和 Worker 未操作，专属子进程、队列与 schema 已清理。此结果证明组件链路，不代替当前用户运行服务已加载新代码的证明。

新增 check_p7_live_ui，复用本地演示空间登录辅助但不执行资料上传/删除。脚本使用真实模型与页面，刷新后按消息 request_id 找回审批，通过新 resume 接口确认或取消、同决定重试、刷新读取终态，并验证数据库。新增 AgentRun 和专属检查点清理，避免旧 P6 清理脚本的外键问题；截图分桌面和移动端。--help 和静态检查通过。实际 --run 在 API 8000 未就绪的预检处退出，未创建测试数据，未执行模型与页面，不能记录 UI 通过。

运行方式：前后端启动后，backend 内 uv run --with playwright python -X utf8 -m scripts.check_p7_live_ui --run --decision confirm，再运行 --decision cancel。每次是真实模型调用，结果待验收。P7 仍未最终关闭；真实页面与边界汇总仍待完成。

### 页面预检地址修正（2026-12-01）

用户报告前端未就绪。实际监听核对：Vite 仅监听 ::1:5173；HTTP localhost:5173 和 [::1]:5173 返回 200，127.0.0.1:5173 连接超时。根因是测试默认 IPv4 地址与 Vite IPv6 回环监听不匹配，不是取消审批失败。check_p7_live_ui 默认改为 localhost:5173，并将错误提示改为包含异常类型、要求采用 Vite Local 地址。未改前端监听配置、未重启服务，未运行模型或审批操作。
2026-12-01 再次预检：当前仅 ::1:5173 监听，无 8000 监听。后端 API 当前未运行/未成功监听，尚未确认其退出原因。脚本提示已区分 API 与前端故障，不再对 API 错误统一提示 Vite 地址。真实页面未执行。


2026-12-01 阶段切换：用户报告页面取消通过，记录为用户报告，非助手亲测。确认模式完整页面验收尚未收到通过证据；用户明确要求开始 P8，沿用户指令推进，未将 P7 最终验收伪记完成。


### 返回 P7 收尾：规范整理与回归（2026-12-01）

用户最新要求：保持前端整齐、按技能整理前后端规范、召回记忆并准备继续 P7。当前恢复到第 7 步，不重复开发第 1～6 步；P8 暂停。

- 本轮亲测：check_code_quality 的 12 个步骤通过，含后端 366 个 Python 文件格式检查、Ruff、前端 Prettier、类型与生产构建、八组共 55 项模拟测试。发现的 58 个静态问题已清理，主要是重复/无用导入、导入顺序及脚本多语句排版。未修改数据库结构、模型配置和 API 契约。
- 前端：参考 Chatwoot Copilot 与 Frappe 工单布局，助手历史按需展开、主体为单一阅读区，工单详情改为正文/记录加属性侧栏；审批只出现一次。六组浏览器模拟测试已通过；规范整理后重新检查受影响页面和模板事件。
- 技能：共享库 code-review、backend-architecture、ui-design；没有为了规范强改现有错误响应或分页契约。
- 历史已验证：检查点生命周期、消息审批绑定、跨独立进程恢复、专属队列链路。
- 用户报告：真实页面 cancel 通过。
- **仍待实测**：真实页面 confirm（含刷新找回、重复确认、数据库唯一工单与清理）。本轮不将模拟测试计为真实模型验收。

下一批按三步收尾：
1. 检查当前服务就绪与真实测试数据条件，不关闭用户服务。
2. 运行 `uv run --with playwright python -X utf8 -m scripts.check_p7_live_ui --run --decision confirm --url http://localhost:5173`，失败先定位再修复。
3. 整理确认/取消与跨进程证据，明确模型间歇超时、无期限执行和 Docker 实际启动等遗留边界，再决定是否关闭 P7。

**必掌握**：checkpoint（检查点）保存执行进度；正式建单防重复依赖数据库约束与事务。UI、格式和模拟通过都不能证明真实模型链路完成。


### 当前空间真实页面与跨进程收尾（2026-12-01）

验收脚本改为显式 workspace-id / knowledge-base-id，默认使用当前消息平台服务与连接知识库；登录辅助支持指定空间，不再引用已删除的旧演示空间。真实 confirm 已通过模型生成、SSE、刷新找回审批、页面确认、同决定重试、数据库仅一张正式工单和终态刷新，专属对话/草稿/工单已清理。check_agent_restart 在五个独立子进程验证真实 PostgreSQL 检查点恢复并完成清理；不等同于重启用户 API/Worker。

真实 cancel 已运行并生成 cancel-desktop.png、cancel-mobile.png，截图位于脚本数据库终态断言之后；因最终进程输出未保留，暂不宣称退出和清理完整验收通过。首次 confirm 在模型生成阶段失败，随后独立生成诊断与完整 confirm 成功；首次失败根因尚未确定，保留稳定性边界，不称全部问题已解决。


### 第 7 步：取消与并发验收闭环（2026-12-01）

本轮实际执行结果（不替代历史记录）：

| 检查 | 实际结果 | 范围 |
| --- | --- | --- |
| check_p7_live_ui --run --decision cancel | 退出码 0；生成、刷新找回、取消、同决定重试、刷新终态、数据库无工单、精确清理通过 | 真实浏览器、API、模型、PostgreSQL |
| check_agent_approval_binding --live | 5 项模拟及真实绑定/版本变化拒绝通过 | 真实数据库与检查点，不调用模型 |
| check_agent_run_concurrency --run | 5/5 通过 | 请求去重、唯一活跃执行、领取竞争、会话所有权、终态 |
| check_agent_approval_resolution --live | 4 项模拟及 6/6 数据库场景通过 | 并发确认、确认取消竞争、事务回滚、提交后检查点补齐、越权拒绝、已确认重试 |

本轮 cancel 对话 65f527ef-05d3-4dc9-9443-7d17b68abdf4 及关联记录已按脚本精确清理，临时登录会话已撤销。所有专属数据库夹具和检查点清理成功，未变更用户已有工单/空间，未重启用户服务。证据截图：backend/test-artifacts/p7-live/cancel-desktop.png 与 cancel-mobile.png。

结合上一轮真实 confirm 与独立进程恢复，P7 持久审批功能主链路已通过。原计划的完整验收仍保留以下待办，不能用功能通过代替：

1. 在专属端口启动隔离 API，等待审批后重启该测试进程，再经 HTTP 恢复；现有五个 Python 子进程测试仅证明持久层跨进程恢复。维护 Worker 重启应采用专属队列，不操作用户进程。
2. create_run 创建的记录没有 expires_at，现有扫描明确跳过无期限记录。后续手写批次应定义 pending/running 默认期限和旧记录策略，不擅自批量过期业务数据。
3. 已有模型/工具次数中间件与单次模型请求超时，但不足以直接证明路由、业务节点与全部工具调用共享一个总时限；需要整理预算作用范围并验证迟到结果不能推进终态。
4. 首次模型生成间歇失败根因未定位，作为稳定性问题继续跟踪。Docker 实际部署属于 P8 交付，不能以配置文件或本轮结果声称已完成。

下一批优先完成隔离服务重启验收脚本，再提供运行期限与预算的完整手写批次。**必掌握**：检查点保证可恢复；数据库事务和唯一约束保证重复确认只产生一次业务结果，两者不能互相代替。测试脚本可直接运行；后端业务改动继续遵守用户手写分工。


### 隔离 API 实际重启验收（2026-12-01）

新增 scripts/check_agent_api_restart.py，专属空闲端口启动原 app.main（无 reload），三个不同 PID、两次实际终止并重启。通过真实 HTTP、登录会话、CSRF、PostgreSQL 与官方检查点验证：未完成消息 409；准备进入 waiting；重启后相同 request_id 找回原 run；确认及重复确认返回同一工单；再次重启读回 completed。退出码 0，专属进程、业务夹具、登录会话及检查点均清理；用户 API/Worker 未操作。

证据：backend/test-artifacts/p7-api-restart/result.json（PID、HTTP 状态和操作，无凭证）；同目录独立日志。父进程仅将原夹具的调用适配成 HTTP，子进程业务和鉴权没有补丁，不调用模型、不模拟业务响应。Windows terminate 属于进程中断恢复验收，不代表优雅退出或 Worker 重启。此前真实模型页面验收单独保留。

测试夹具最初没有密码且邮箱为 example.invalid，真实登录条件及邮箱响应校验拒绝；现仅改专属测试用户为随机合规密码哈希与 example.com 邮箱。未放宽生产鉴权/邮箱规则、未发送邮件。api_client 新增可选 base_url，旧测试默认端口不变。Ruff 检查通过。

可复制验证命令（backend 目录）：uv run python -X utf8 -m scripts.check_agent_api_restart。

下一步：维护 Worker 专属队列重启验收，以及无期限执行/总时限的后端手写批次；P7 尚未整体关闭。必掌握：API 进程内存消失后仍能恢复，证明执行事实存于数据库；不等于远程模型请求能从中断点续传。


### 维护 Worker 停机与重启消费（2026-12-01）

扩展 scripts/check_agent_queue_live.py --restart 并实际执行，退出码 0，Ruff 格式和检查通过。原 Beat→Redis→Worker→PostgreSQL 链路先通过，再停止本次 Beat 与 Worker、清空专属队列旧调度消息；在无消费者期间投递原 agent.expire_runs 任务，检查队列积压且数据库仍为 running；启动不同 PID 的新 Worker 后记录变为 expired/execution_expired。原已过期记录 updated_at 不变、已完成记录保持 completed。最终清理本次队列、隔离 schema 和全部子进程。

证据：backend/test-artifacts/p7-queue/<本次随机目录>/result.json 记录两个 Worker PID、停机积压数量与终态保护；同目录保存进程日志。测试运行原扫描函数，只有业务 Session 指向隔离最小表；真实 Redis、PostgreSQL 与 Celery solo，不调用模型、不操作用户 Worker。只证明停机期间排队的任务在重启后可消费，不代表任务执行中强杀后的消息重投、Redis 故障恢复或生产多进程部署已通过。

可复制验证（backend 目录）：uv run python -X utf8 -m scripts.check_agent_queue_live --restart。

本轮只修改验证脚本与文档。下一批建议手写：为新 pending/running 执行设置有限期限，并定义整轮生成时限及超时后迟到结果保护；旧无期限业务记录不自动批量改写。P7 尚未整体关闭，原模型间歇失败根因仍待定位。

**必掌握**：Worker 停机时，持久队列保留待处理任务；重启后的扫描必须幂等，不能覆盖已完成状态。消息可重新消费不等于业务可以重复执行。


### 执行期限与生成总时限：手写批次（2026-12-01）

提供配置、create_run 新记录截止时间、stream_agent 总时限包装器三处配套代码，业务代码待用户保存。建议新执行期限 900 秒，生成总时限 180 秒；重试返回原记录，不延长期限，不批量改旧无期限记录。已有 claim/mark_waiting/finish_run 截止检查继续保留。

助手新增 scripts/check_agent_deadline.py：--preview 仅在内存加载拟交付包装器，6 项离线检查通过，含正常事件、等待超时关闭、片段不重置预算、内部 TimeoutError 不误归类、吞取消后的迟到事件拒绝、主动关闭传播。Ruff 通过，未连接真实模型或数据库；不是上线完成证明。

总时限覆盖综合助手 stream_agent 内的路由、模型和工具等待，不包括独立 knowledge 模式、用户审批等待，也不能回滚工具已提交副作用或强杀同步线程。正式建单仍由审批接口完成。保存后运行无 --preview 验收、原 stream/entrypoints 回归，再验新记录截止时间与迟到收尾的真实数据库行为。P7 保持进行中。


2026-12-01 手写报错定位：实际已保存配置与 create_run 截止时间，但 service.py 仅重命名了旧函数，缺少 stream_agent 公共包装器，导致六项测试同一 AttributeError；run_service.py 的 datetime 导入重复。业务文件未代改，给出补齐说明。助手修复测试前置检查，要求两个入口同时存在；--preview 支持只保存旧函数重命名的状态，内存六项通过，不记为业务实现验收。


### 用户保存后的期限与真实数据库验收（2026-12-01）

用户先报告三组检查通过，本轮助手重新检查实际文件并亲测：check_agent_deadline 6/6、check_agent_stream 8/8、check_agent_entrypoints 3/3，无 --preview，均通过。配置、公共包装器和 create_run 截止时间已实际保存。仅整理导入顺序与格式，未改变手写业务逻辑；Ruff 通过。

扩展 check_agent_run_concurrency --run：原 5 项并发场景全部通过，新增 4 项真实 PostgreSQL 期限验收通过：新记录截止时间落在配置期限区间；同请求重试原截止不变；过期 pending 拒绝领取且新请求释放活动名额；过期 running 的迟到 completed 被拒绝且事务未写入；旧请求返回原 expired 记录，不能复活或造成第二条活动执行。测试使用专属 UUID 业务记录并全部清理，不调用模型或生产扫描任务。

本轮完成了新执行期限与综合助手总时限的保存后验收。证据不可扩大：总时限为异步协作取消，不保证终止阻塞线程或回滚已提交草稿；独立 knowledge 模式未接该包装器；已有无期限执行仍按原保护策略不自动过期。模型/工具次数限制仍为业务分支内次数，路由模型调用另计。模型间歇失败、生产负载和部署恢复尚未根治或验收，不能宣称生产稳定性全部完成。

**必掌握**：重试复用原执行及原截止时间；到期后拒绝迟到结果，新请求才能创建新的执行。本轮无新的建议手写代码；脚本可复制运行：uv run python -X utf8 -m scripts.check_agent_run_concurrency --run。下一步按上述边界做 P7 最终范围审查，不能把生产运行边界静默视为通过。


### 最终范围核对与新增超时缺口（2026-12-01）

核对原 P7 计划、实际代码与已有证据：审批固定草稿、HTTP 恢复、并发唯一工单、API 重启、维护 Worker 停机消费、新执行期限已验收。业务生成图与审批恢复图分别构建，当前承诺是审批可恢复，不能扩大为生成中任意模型/工具节点可断点续跑。路由调用未计入业务节点模型次数上限；完整步骤/耗时轨迹未形成原计划中的统一展示。撤权、资料删除/切换的审批集成验收证据仍需单独汇总，不能仅引用通用无权限测试替代。main.py 冗余实例的旧待办已经过时，当前只有一个 app 与一个 lifespan 检查点上下文，顶部状态已修正。

本轮新增 test_cancelled_source_cannot_finish_as_success，真实保存代码复现：先输出部分文字，底层等待超时后吞掉 CancelledError 并正常返回，外层 StopAsyncIteration 分支直接 return，使调用方可能按完成收尾。原有六项仍通过，此项失败。修正建议为 StopAsyncIteration 分支先判断 timer.expired()/单调截止时间，到期抛 AgentLimitError；助手仅更新测试内存预演代码，7/7 通过，未代改用户业务代码。

当前明确阻断：上述超时结束分支待用户保存与无 --preview 复验。P7 不标记整体完成。保存后优先补审批前后撤权/依据失效集成证据，再按原方案确认剩余执行轨迹和模型预算范围，避免默默缩减验收要求。


### 超时修正复验与审批失效条件集成验收（2026-12-01）

用户报告修正完成，本轮读取实际保存实现并运行无 --preview：check_agent_deadline 7/7、check_agent_stream 8/8 通过，吞取消后正常结束的超时误判缺口已修正。

扩展 check_agent_approval_resolution --live，真实 PostgreSQL 与官方检查点执行，原 4 项模拟、6 项事务/并发场景全部通过。新增等待审批后的七类条件变更：成员移除、知识库改为仅管理者可见、依据文档逻辑删除、切换生效版本、取消发布、草稿版本变更、草稿到期；全部被实际业务异常拒绝，数据库执行保持 waiting、草稿 pending、无 Ticket，检查点没有写入决定。恢复有效条件后同一执行成功生成一张工单作为正向对照。

夹具审批人改为普通成员，另一个账号为空间所有者，避免用现实业务不允许的所有者移除操作证明权限。测试文档/版本/父片段为专属数据库夹具，不上传文件、不索引、不调用模型；无生产接口或函数替换用于新增失效检查。撤权/失效在恢复请求之前提交，未证明撤权与确认同时提交的竞争语义。全部专属工单、草稿、执行、检查点、资料、账号与空间已清理，退出码 0。脚本 Ruff 格式整理完成。

本轮只修改验收脚本，未修改业务文件。可复制：uv run python -X utf8 -m scripts.check_agent_approval_resolution --live。必掌握：生成草稿时有效不代表确认时仍有效，确认必须重新检查权限和依据。

下一步剩余原方案范围：统一模型调用预算（包含路由调用），以及真实执行步骤/耗时展示；当前只承诺审批暂停点恢复，不宣称生成过程任意节点重启续跑。P7 尚未按原完整方案关闭。


### 统一路由与业务模型预算：待手写批次（2026-12-01）

核对当前主图：START→router→单个业务/闲聊/追问节点→END，无回路，每轮一次路由。提出总模型预算包括路由一次，业务节点官方 ModelCallLimitMiddleware 使用总数减一；总数为一时业务/闲聊拒绝新增调用，固定追问仍允许。工具次数与总时限保留原实现；旧 create_product_agent 不含路由，本批不减其预算。此口径为应用模型调用次数，不计供应商 SDK 内部网络重试，也不代表 token/费用预算。将来图增加路由循环或多分支时须升级共享计数，不能沿用固定减一。

助手新增 scripts/check_agent_model_budget.py，读取已安装官方中间件实现并执行真实 LangGraph/官方限次中间件、离线模型工具：--preview 在内存加载拟交付修改，7/7 通过（上限一固定追问、拒绝闲聊/业务；上限二闲聊成功/工具后续模型拒绝；上限三工具往返成功；请求预算独立）。未代改业务代码，保存后须无 --preview 复验及原 stream/business_nodes 回归。

下一步用户保存统一预算，随后接真实执行步骤与耗时展示；P7 尚未完整关闭。必掌握：路由判断也是模型调用，必须计入整轮预算。


### 统一模型预算保存后复验（2026-12-01）

用户报告全部通过；助手核对 graph.py 与 service.py 实际保存内容后，无 --preview 运行 check_agent_model_budget 7/7、check_agent_stream 8/8、check_agent_business_nodes 5/5，全部通过。共 20 项离线检查，不调用真实供应商模型或数据库。路由计入总预算，旧无路由构造器保持原上限。统一模型预算本批完成，下一批为真实执行步骤与耗时展示，P7 暂不整体关闭。

### 执行步骤与耗时：持久化契约手写批次（2026-12-01）

本批先提供 ExecutionStep/ExecutionTrace、Message.execution_trace JSONB 字段、新迁移与 finish_turn 保存参数。步骤只允许预定义类别、终态和非负整数毫秒，编号连续，最多 100 条；有步骤必须有总耗时。旧消息为空记录，耗时未知，不补造历史数据。不存提示词、模型思考、工具实参或异常原文。步骤计时、实时事件及前端展示尚未接入，不能视为执行轨迹功能已完成。

核实当前 Alembic 唯一 head 为 b92c840e713a，新拟交付 revision 为 c04e73b98a12。业务代码和迁移仍待用户保存，助手未执行迁移。新增 scripts/check_execution_trace.py；--preview 仅内存验证拟交付结构，5/5 通过，Ruff 通过。无 --preview 还会检查模型/历史字段以及实际 finish_turn 的保存和重复收尾保护（模拟会话，不是真实数据库）。保存后须先升级迁移，再无 --preview 运行；真实 PostgreSQL 往返与页面刷新验收留到事件、前端链路齐备后。

必掌握：实时进度事件与最终持久化摘要是两种用途；总耗时不能将可能嵌套的模型/工具步骤简单相加。下一批使用服务端单调时钟记录真实执行边界，覆盖异常及取消收尾，再由助手接前端展示。P7 保持进行中。


### 2026-12-01 前端公共控件修整

用户开始应用已接入技能；本轮处理焦点和提示文字，详情见 p8-learning-progress.md 最新记录与 frontend-skill-refinement-plan.md。规范检查顺带清除 graph.py 重复导入并格式化 graph.py/service.py，不改变统一模型预算和超时规则。P7 真实执行步骤与耗时展示待办保持，未宣称阶段完成。


### 执行步骤与耗时：直接实施及验证（2026-12-01）

用户明确授权本批由助手直接修改并测试，覆盖此前待手写契约、实际计时及前端展示。已增加 ExecutionStep/ExecutionTrace、Message JSONB 字段、finish_turn 原事务保存及历史返回。真实数据库迁移 b92c840e713a → c04e73b98a12 已执行成功；旧消息默认空记录，不伪造耗时。

新增 conversations/execution.py：每轮独立服务端单调时钟，官方 LangChain 模型/工具回调记真实边界，路由模型按节点元数据识别；知识问答记录问题整理、检索、回答和权限校验。锁保护并行回调，按开始顺序编号，封存后忽略迟到回调；取消时保留中断步骤。只记录类别、终态、毫秒，不保存提示词、工具实参或模型思考。实时 SSE execution 发送已结束步骤摘要，不显示虚构百分比；最终摘要与消息一起保存。异常断电/进程硬杀前尚未收尾的轨迹不承诺持久化，只有正常收尾或可协作取消时保存。

前端两类对话复用 ExecutionSummary，默认折叠、显示步骤状态及总耗时，历史加载复用同一字段；旧消息无记录则不展示。页面验收发现发送按钮悬停灰底白字，改用公共 primary 样式并复验通过。

助手实际验收：check_execution_trace 8/8、check_execution_live 4/4 计时/官方回调检查；后者另以真实 PostgreSQL 外层回滚事务验证综合助手与知识模式流式保存、另开 Session 历史读取、重复收尾保护及真实流提前关闭后的 stopped 记录。模型为离线模型，知识检索/改写为模拟，未调用外部供应商；专属夹具随外层事务回滚清理。check_agent_stream 8/8、check_agent_deadline 7/7、check_agent_model_budget 7/7 回归通过。Ruff 和前端类型检查/生产构建通过。

check_reference_layout_ui 使用真实 Vue 页面与模拟接口通过：新增执行详情展开/耗时展示检查，保留引用、审批卡、会话行为及 1672/1440/1280 桌面尺寸检查。展开截图 backend/test-artifacts/reference-layout/execution-expanded.png 已人工查看。此证据不等于真实供应商模型 + 浏览器 + 数据库全链路验收。

本批功能已实现。必掌握：总耗时使用独立单调时钟，不把可能嵌套的各步骤相加；中断不记为成功。下一步 P7 最终范围与已有证据汇总，供应商间歇失败、任意生成节点重启续跑及生产级恢复边界仍沿用此前声明，不随本批自动关闭。无需用户手写本批代码。


### 2026-12-02 模型稳定性收尾（P8继续暂停）

用户同意先查售后链路稳定性，再返回P8。已统一环境配置与网页数据库配置的模型HTTP连接策略：不继承系统代理、不跟随重定向，复用每轮作用域并关闭客户端；没有增加超时、模型预算或自动重试。此前系统代理造成超时只是待验证假设，移除代理后全工具链仍出现超时，不能将代理差异称为唯一根因。

助手实际证据：check_model_runtime_scope 2项通过，新增坏代理环境下真实本机HTTP请求和双客户端关闭检查；check_agent_model_budget7项通过；check_model_configuration5项通过；check_code_quality12/12通过。真实qwen-plus缺产品问题已追问产品名称或型号，未进入假设UUID的业务查询；真实模型单草稿保存成功。check_agent_draft_live新增显式--confirm，真实模型草稿→同一草稿确认建单→重复确认返回同一编号，数据库仅1张，通过。只清理本次UUID标题/身份/编号精确匹配的测试草稿与工单，未改现有业务数据。此测试限制仅开放prepare_ticket，不是完整产品/知识查询链或浏览器审批验收。

真实全工具流程两次失败于外部模型请求超时（一次旧客户端，一次统一后客户端），未到知识检索阶段；本轮不宣称全工具售后链和间歇超时已根治。check_ticket_confirmation_live真实PostgreSQL并发确认/取消、重复确认与清理通过，与模型测试分开记录。未下载或切换默认模型，未扩大调用上限。

必掌握：模型网络成功、工具草稿保存和正式确认是三种独立证据；单草稿成功不能替代全工具链稳定性验收。下一步在保留固定总预算下定位完整工具请求的供应商延迟/失败阶段，再进入P8第4步；P8尚未恢复推进。本批助手直接实现，用户无需复制代码。


### 2026-12-02 完整售后链路定位与提示词5版

新增实际流式诊断：check_agent_draft_live复用ExecutionRecorder，记录routing/model/tool阶段实际耗时；HTTP事件仅打印流式标志、token上限参数、格式类型、工具数量及字节数，不输出正文、工具实参、URL、请求头或凭据。JSON摘要保存在backend/test-artifacts/model-stability，后续报告包含prompt_version、工具名、回调实际模型名及失败异常类型；早期报告没有这些字段，不追补伪造数据。报告写入失败仍在finally执行精确测试数据清理，审查发现的此项缺陷已修复。

实测定位：f14722d798bf4553b2b9c9412641a534在首次routing等待响应头超时61.6秒；临时function_calling协议对照仍在routing超时，未有效，已恢复原JSON Schema协议，未保留该实验修改。另一次edbf8a516b3a47d6b087aba322d350d8路由及所有工具请求成功，但产品查询多用一轮后，检索完成时业务模型3次预算已用尽，未保存草稿。没有提高4次总模型/6次工具预算，没有增加超时或自动重试。

提示词版本2026-12-02.5：售后唯一产品搜索结果已有数据库ID和详情时不再get_product或重复搜索；搜索工具与详情工具描述同步明确。最终039a87170a0f45b78c726339541b77a0真实qwen-plus流程通过：routing2495ms，search_products6ms、search_knowledge真实向量检索1791ms、prepare_ticket真实保存11ms，三个业务模型耗时2871/1108/6779ms，合计服务端记录16075ms。本轮真实来源UUID写入草稿并重新校验；同一草稿确认、重复确认返回同一工单，数据库仅1张，结束后精确清理。此为真实模型+实际数据库/检索/确认Service，不是HTTP或浏览器完整链路。

随后独立样本ba9a12043f0c44828bac1d4c86a1fe4d仍在routing超时62.2秒，实际工具调用0次。计划两次独立样本在第一次失败后停止，不能写成两次都通过。本机Ollama qwen3.5:4b进程级对照（没有更改.env、数据库默认配置或下载模型）：routing26.5秒、真实search_products和search_knowledge通过，最后模型未调用prepare_ticket，保存次数0，未通过完整链路。测试脚本校验提示改为显示实际次数，避免把未调用误报为重复保存。

已过检查：check_prompt_catalog3项、check_agent_business_graph7项、check_agent_model_budget7项、check_code_quality12/12。真实模型能力与网络仍有明确失败证据；一轮完整成功不能视为间歇超时根治，也不能将本地模型标记为售后可用。P8保持暂停。必掌握：阶段计时用于分清未收到模型响应与工具检索失败；模型支持一次工具探测，不代表能稳定完成整条业务链。下一步需解决当前云端响应不稳定或使用经过完整业务能力验收的模型，再决定恢复P8。


### 2026-12-02 连接阶段定位补验（P8继续暂停）

本轮延续稳定性收尾，只修改 check_agent_draft_live.py 的诊断能力，未修改业务模型、调用预算、超时或默认供应商。使用 httpcore trace 扩展记录每次请求的建连、TLS、发送与接收阶段，严格白名单保存 phase/status/elapsed_ms；不保存事件 info、请求头、地址、正文或异常原文。原精确测试数据清理仍由 finally 保证。原始传输事件不等于业务结果：流提前关闭可能在完整响应后产生 receive_response_body.failed，必须结合业务执行轨迹判断。

本轮实际对照：相同分类消息经 SDK 流式/非流式各两次，四次均成功（3.17/0.69/0.92/0.70秒）；四工具请求仅替换输出长度参数 max_completion_tokens/max_tokens，均HTTP200（2.172/2.422秒）。对照请求不是完整售后链，不足以证明稳定性，也不支持直接更改协议。

完整真实链两次仍失败：ddc76c617b314251be47d243a4999d1a 分类2966ms通过，首个业务模型60679ms超时；新增传输诊断后的342fbb7b500c42d0846cf21c2a3b82b8 分类4238ms通过，业务模型65710ms失败，实际工具0次。第二次报告显示业务请求TLS及正文发送于5703ms完成，接收响应头在65703ms失败，约60秒等待响应头。能排除该次是产品查询/知识检索/建单耗时，不能据此区分网络路径与供应商服务端原因。测试记录均已精确清理，没有新增正式业务工单。报告在 backend/test-artifacts/model-stability/。

白名单异步断言实际通过：仅接受允许的阶段/状态，丢弃任意事件与含敏感值的info。行为与测试静态复审无新增发现。下一步需要在相同完整请求上取得网络或供应商侧证据；不通过反复重试、扩大预算或伪造草稿宣称修复。P8仍暂停，稳定性未完成。必掌握：HTTP成功、完整业务成功、持续稳定是不同验收结论。本轮助手直接修改脚本，无需手写；可复制验证仍为 uv run python -u -X utf8 -m scripts.check_agent_draft_live --run --full --confirm。
本轮最终检查：check_code_quality 12/12通过（静态、格式、前端构建及模拟回归）；未新增页面改动，未重启运行服务。


### 2026-12-02 备用云端模型与网络路径对照

用户授权对比现有云端与备用模型，未授权改变默认配置。本轮通过当前百炼连接只读查询模型列表，实际列出 qwen-plus/qwen-flash/qwen-max，选择 qwen-flash 作进程级对照。没有修改.env、数据库默认模型、业务代码、提示词、超时或预算。

完整链证据：qwen-flash 的 a7dac9fac86d46048d52d71bf182b559 分类61238ms超时；qwen-plus 的2134e759fe38465dac35839849103152 分类61497ms超时。两样本部分时间重叠执行，均工具0次，不能据此选择备用模型。移除HTTP诊断钩子的2a96167d0a0f4cba80f9277c977fd145仍分类61230ms超时，故不是该钩子单独造成。全部本次测试记录已精确清理。

补充只读对照：同一完整分类内容单独SDK调用2.38秒成功；拦截直接调用与业务图的出站请求，URL、完整正文、请求头和extensions均相同（只打印相等结果，不输出敏感值）。无记录器/带记录器的业务图短样本均20秒超时；随后同进程直接/业务图对照分别2.70/1.94秒成功。这些结果不支持将业务图或记录器认定为必然根因。

网络证据：实际socket peer为198.18.1.137:443，本机运行FlClash及其Core/Helper服务。该虚拟地址与透明代理路径吻合，trust_env=False不证明绕过TUN。通过阿里公共DNS HTTPS查询获得域名A记录；仅本次模型HTTP请求替换目的IP，保留Host、TLS SNI和证书校验，未改hosts/DNS/系统代理。该对照54b528ab63464e6dbecfbc8984ef598a分类2175ms成功，首个业务模型60595ms等待响应失败；使用真实IP仍可能经过TUN，不能宣称已直连或代理就是根因。原始报告不包含实验条件字段，以上映射明确记录其测试条件，不能当普通默认配置样本使用。

结论：本轮没有经过完整流程验收的备用模型，默认配置保持原样；没有新的生产代码修改，不重复全套构建，上一轮12/12质量检查证据保持其原范围。本轮只更新进度文档。下一步有区分价值的实验为短时关闭FlClash TUN再做完整链对照，但会影响其他应用，需用户授权系统级网络变更或由用户操作；未擅自关闭。P8继续暂停。必掌握：模型切换不能绕开共享网络故障，公共DNS地址也不等于绕过透明代理。本轮无需手写。


### 2026-12-02 用户指定 qwen3.7-flash 对照

当前账号模型列表实际提供 qwen3.7-flash，本轮按用户“试一下3.7flash”使用进程级 LLM_MODEL 覆盖调用原完整验收脚本。报告 ff3057fb833c48b38ba17b04d3ae0973 记录实际模型 qwen3.7-flash：routing 61270ms超时，尚未执行任何业务工具，无草稿或正式工单；清理完成。未改默认配置、系统代理、提示词或超时。本轮只执行真实验收并更新本记录，无生产代码改动。模型未通过本次完整流程，不能推断它在其他网络下不可用；网络路径对照仍待授权，P8保持暂停。


### 2026-12-02 用户授权短时关闭TUN对照通过

用户“那就下一步”承接临时关闭FlClash TUN并恢复的请求，本轮通过现有应用界面关闭虚拟网卡，保留全局模式和系统代理，不修改项目默认模型。初次使用生成的config.yaml判断状态发现文件未实时更新，随即以实际界面截图和shared_preferences.json中patchClashConfig.tun.enable核验；没有把旧config.yaml当作恢复成功证据。

TUN关闭时域名解析返回公网A记录（不再为198.18虚拟地址）。qwen3.7-flash进程级完整测试6275d8c84016470599af28f0e512d9d3通过：分类14307ms，产品查询6ms与知识检索2616ms，草稿保存19ms；总耗时24126ms。实际模型调用search_products/search_knowledge/prepare_ticket，来源为实际知识检索UUID，数据库草稿状态/身份/版本正确；确认建单及重复确认返回同一张工单通过。精确清理本次草稿/工单完成。此为真实模型与数据库Service链，不是浏览器/HTTP用户确认验收。

测试子进程退出后finally恢复TUN；实际偏好enable=True及界面蓝色虚拟网卡开关均已核对，原系统代理和全局模式保留。没有关闭代理进程或修改默认模型。该样本支持透明代理网络路径是重要影响因素，不足以证明唯一根因或长期稳定。后续可在用户授权下为模型域名配置直连路径并复验；目前恢复原网络设置，不能宣称日常使用已永久修好。本轮无业务代码改动，不重复已有质量检查。必掌握：一次完整成功与持续稳定分开验收；临时系统设置必须恢复并核实。
