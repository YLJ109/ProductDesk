# ProductDesk 开发进度与阶段实施计划

更新：2026-11-29。

## 文档边界

原始路线来源：本地交接包 `ProductDesk-handoff-2026-11-25/方案/ProductDesk-开发方案-v0.1.md`。
该交接包为历史快照，不随本文件提交。本文件维护当前进度、已确认变更和阶段实施顺序；未列出的后续功能不视为已完成。

路线仍为：P1 产品业务 → P2 登录认证 → P3 SaaS 基础 → P4 文档处理 → P5 RAG → P6 工具与售后 → P7 图编排 → P8 交付。P9 为选做实验。

## 当前进度

| 阶段 | 状态 | 已有结果 / 限制 |
| --- | --- | --- |
| P1 产品业务 | 已完成本机功能验收 | 新增、详情、分页、筛选、编辑、归档；SKU 唯一、事务、版本冲突；P3 已补充空间隔离 |
| P2 登录认证 | 已完成本机功能验收 | 验证码与密码登录、自动注册、首次设置密码、找回密码、退出、Cookie/Redis 会话、CSRF、CORS、人机验证 |
| 结构与配置整理 | 已完成 | 前后端按职责拆分；业务异常集中；认证策略与 Cookie 名称/路径由环境配置读取 |
| P3 SaaS 基础 | 已完成本机功能验收（用户反馈） | 空间、成员、邀请、权限、产品归属、前端切换与跨空间验收 |
| P4 文档处理 | 已完成本机功能验收（当前阶段范围） | TXT/MD 与真实 MinerU PDF、正文产物、页面预览/刷新/失败重试已验证；任务查询、超时/重试数据库测试用户反馈通过；维护 Worker 消费计数持续增长。SDK资源限制等运行加固另列，索引与发布归P5 |
| P5 RAG | 暂不推进 | 用户要求先完成 P4；TextChunk 仅提供过示例，未作为已实现功能 |
| P6–P9 | 未开始 | Agent 与交付等后续阶段 |

已有证据：结构调整时七套后端回归共 190 项断言、六个专项脚本、20 项浏览器集成检查；后续配置修改通过认证/重置/人机验证共 90 项检查及自定义配置验证；Cookie 配置修改通过 27 项认证检查与自定义名称/路径验证。前端构建通过。这些是各次修改的验收记录，不表示 P3 或生产部署已验收。

浏览器集成使用实际 FastAPI、PostgreSQL、Redis，邮件出口替换；不等同于生产网络测试。历史 P1 验收文档中的“无登录”描述对应当时阶段。

## 当前接续点（优先读取）

- P4收尾：用户确认最新真实PDF正文已看到，此前确认预览、刷新重开、失败重试成功。助手只读核对PDF任务 succeeded、mineru-vlm-v1，产物2862字符有效；前一PDF6351字符亦确认MinerU。maintenance@OneZeroNine 在 uptime2327秒时累计消费38次，在2408秒时39次，期间未手动投递，结合现有Beat进程及60秒配置确认维护队列持续被消费；该计数不证明每轮errors=0。结合用户已通过的超时数据库、重试、任务查询测试，P4按当前功能范围完成本机验收。未进行生产压测、SDK ZIP资源限额、严格阻塞总超时、每轮维护成功审计、真实多连接并发压测；预览数据库专项未单独确认。P5保持暂停，等待用户明确继续；本轮只更新收尾文档，不提交Git。

- 2026-11-29 用户反馈新PDF页面显示正在解析。助手只读数据库确认该任务 0c79cbd6-6948-43bb-b5c7-0a90484dd5d1 已于北京时间12:09:31成功，attempt1，解析器mineru-vlm-v1，有正文关联；此前bbf43a10任务也确认是MinerU PDF。版本status仍parsing是当前P4模型约定，预览完成状态取Job.succeeded，不应直接将版本改published。只读Worker检查当前无活跃任务，并出现重复parser节点名警告（多个解析Worker），未停止用户进程。维护节点统计曾执行38次expire任务，证明实际消费但未单独获得每次成功结果；不能据计数宣称errors=0。

- 用户明确先完成P4，停止推进P5。随后用户确认真实页面“预览、刷新后重开、失败重试都已成功”，对应三项验收通过。助手扩展Edge模拟API测试，实际延迟旧版本正文响应，确认切换版本后不覆盖新正文；完整浏览器检查通过，临时前端进程已关闭。观察到解析/维护Worker及Beat进程存在，但未读取到维护消费日志，不能以进程存在替代消费验收；最后需确认 maintenance 终端出现 parse expiry total=... errors=0。后端入口已核对为 uv run python -m app.main。

- 开始 P5 最小步骤：指导用户在 modules/rag/schemas.py 追加 TextChunk，字段 chunk_index（整份文档从0递增）、block_index（原解析块从0计数）、text、page_number（未知为空）。代码仅在回复提供，尚未保存；不含向量、数据库编号或客户端归属输入。下一步核对保存后通过 LangChain 文本切分器实现，保留块和页码来源；P4真实页面/重试/定时消费未单独确认，仍留在验收清单，不宣称P4全部完成。

- 用户反馈 check_parse_results 最新任务 bbf43a10-b588-47cc-be16-c9a442611f6d succeeded/attempt1/正文1块6351字符，记录真实解析产物有效；文件类型和页面行为未提供，不扩大为PDF云端或完整页面验收。机械补齐 frontend/src/types/document.ts 上传响应的 job: JobRead，与后端 DocumentUploadResponse 对齐。下一步确认该文档页面预览及刷新后仍可读取；失败重试与定时消费仍按验收文档确认。P4约90%，无需重复已通过的数据库/产物检查。

- 新增 scripts/check_parse_results.py 只读产物验收：最近任务/指定编号，空间关联、任务成功、产物存在且符合 ParsedDocument、解析器版本匹配、正文非空；关闭数据库会话后读文件，不调用云端、不发消息、不输出正文/存储路径。无记录或未全部通过返回非零。新增6项模拟检查通过，Ruff和CLI帮助通过；未读取真实业务数据。使用方法已写入 docs/p4-acceptance.md，下一步用户运行 uv run python -X utf8 -m scripts.check_parse_results --limit 1，结合真实页面预览确认；P4仍约90%。

- 2026-11-29 用户反馈上一轮 check_job_api 全部通过，记录为真实 PostgreSQL/Redis 任务查询（含按版本定位）权限验证通过；不扩大到未单独反馈的预览数据库专项或云端闭环。下一步真实页面验收：解析 Worker 启动，上传 TXT/MD 与 PDF，确认预览正文、刷新后状态恢复，以及失败重试后的自动更新；步骤见 docs/p4-acceptance.md。P4 保持约90%，待真实闭环确认。

- 补齐 check_job_api 的按版本真实 PostgreSQL/Redis 权限检查：角色、内部知识库、跨空间、删除/归档、错配关联、未知/非法版本与 no-store。助手仅运行 Ruff，通过，未执行真实数据库测试。扩展预览浏览器检查，验证 queued 状态关闭后超过3秒不再请求任务；系统 Edge/模拟 API 测试通过，测试启动的前端进程随后关闭。新增 docs/p4-acceptance.md 列出自动检查、真实上传/刷新/版本/重试与定时维护验收。P4 当前约90%，剩余主要是真实闭环验收及已注明的 SDK 资源/阻塞限制；下一步用户运行 uv run --with httpx python -X utf8 -m tests.check_job_api，随后按验收文档确认真实 PDF 正文与任务状态。

- 前端 JobRead 与 jobs API 已由用户保存。助手完成预览弹窗任务状态与管理员重试：按版本查询，queued/running 每3秒串行轮询，隐藏页面暂停、恢复后查询、终态停止；轮次隔离迟到响应且同轮次最多一个状态请求。成功获取正文，失败展示提示，管理员重新解析使用POST/统一CSRF，提交时禁止切换版本/关闭并向父页同步busy离页保护。页面成员权限仅控制按钮，后端继续校验。pnpm构建通过，Edge模拟API浏览器测试覆盖查询、重试CSRF、queued→succeeded自动更新、普通成员无重试、窄屏等，通过且截图复核；未调用真实队列/MinerU。用户另要求AI教学图，已生成 docs/assets/request-to-worker.png，并写 docs/request-to-worker-learning.md，说明CSRF/CORS/Cookie、登录与数据库Session、SessionDep、Job/消息/队列/Worker/Redis/Beat；图中文字runing拼写与存储示意差异已在文档说明。真实状态/重试页面闭环待用户验收。
- 按版本定位任务服务/API已保存；新增3项定位/权限委托测试、扩展2项GET/no-CSRF/no-store/未登录HTTP检查，与重试业务/API共18项通过，Ruff通过，均模拟外部依赖。下一手写 frontend/src/types/job.ts（JobStatus/JobRead）与 api/jobs.ts（按版本查询、重试），尚未保存；之后助手实现预览弹窗任务状态轮询/管理员重试。上传响应前端仍待补job类型，不能靠上传时内存编号定位历史任务。
- get_parse_job_by_version 仓储已保存，Ruff通过。下一手写 get_parse_job_for_version 服务：按空间/版本定位任务，无任务404，有任务调用原 get_job 检查成员和知识库权限；GET jobs/by-version/{version_id} 返回 JobRead/no-store。代码尚未保存；该两段路径不会与单段 /{job_id} 冲突。保存后补权限复用和HTTP测试，再给前端 Job 类型/API，Vue轮询重试随后实现。
- 用户反馈重试数据库测试通过。开始前端状态接入前发现版本列表没有任务编号，active_version_id 也不能代替任务编号。下一手写仓储 get_parse_job_by_version：限定空间、document_version_id、type=parse_document，已有 uq_jobs_version_type 保证唯一。随后加按版本获取任务服务/API，复用 get_job 的成员/知识库权限，前端再轮询任务状态与重试。尚未保存；已有上传响应虽有 job，前端类型未同步且不能解决刷新后历史文档任务定位。
- 重试 POST API 已保存。新增 check_parse_retry_api，保留真实 require_current_user 的 CSRF/Origin 逻辑，仅替换认证后端和业务，覆盖202/no-store/用户编号、401、缺失/错误CSRF、恶意Origin、权限403与冲突409；与业务共13项通过。新增 check_parse_retry_database，真实PostgreSQL保存点、模拟队列，验证管理员重试、重复拒绝、版本冲突/已有产物/生效版本/运行中拒绝回滚、领取轮次递增和旧轮次隔离、队列失败保留queued、回滚。助手只运行Ruff/导入，通过；用户下一步运行 uv run python -X utf8 -m tests.check_parse_retry_database。前端任务状态与重试入口尚未实现。
- retry_parse_job 与 JobRetryConflictError 已保存，重试业务8项模拟测试通过（权限、缺失/归属、状态类型、原子冲突、版本冲突异常进入事务回滚、提交失败不发送、提交后发送、队列失败保留queued响应）。已注册 JobRetryConflictError→409/no-store。下一手写 jobs.py POST /{job_id}/retry，202/JobRead/no-store，复用 CurrentUserDep 已有写请求 CSRF 检查；尚未保存。随后补真实鉴权/CSRF接口与数据库轮次/回滚测试，前端失败重试和任务展示仍未实现。
- reset_failed_document_parse 已保存核对，Ruff 通过。下一手写重试业务 retry_parse_job（services/job.py）及 JobRetryConflictError：管理员授权，任务有效知识库关联，限定 failed parse 状态，按当前 attempt 原子排队，同事务重置无产物且非生效版本；冲突抛异常回滚，刷新后转 JobRead，提交后入队，发送失败保留 queued 供手动补投。代码尚未保存；HTTP409映射、POST/CSRF、测试/前端仍待接入，queued自动补投仍未调度。
- requeue_failed_parse_job 已保存，Ruff 和 PostgreSQL SQL 编译通过，未数据库执行。下一手写 reset_failed_document_parse：按空间、未删除文档、非当前生效版本限定，将 failed 且无 parsed_object_key 的版本改 uploaded 并清 parser_version，不提交。尚未保存；后续在管理员授权事务中先条件排队任务再重置版本，失败回滚，提交后入队。
- 用户反馈定时扫描启动步骤“可以了”，记录本机启动正常，不额外推断已观察定时消费日志。开始失败重试手写：仓储 requeue_failed_parse_job 限定空间/任务/类型/failed/expected attempt，重置 queued、progress/error/heartbeat，保留 attempt（下一次 claim 原子 +1），不提交。代码尚未保存；后续同事务将无产物的 failed 版本改 uploaded、管理员权限、提交后入队、写接口 CSRF/409 和数据库旧轮次隔离测试仍待实现。
- 用户反馈 check_parse_expiry_database 18 项通过。已接 Beat：Settings/.env/.env.example 新增扫描开关、间隔60秒、无心跳1800秒、批量100；任务路由 knowledge.expire_parse_jobs 到独立 .maintenance 队列，消息过期时间等于扫描间隔。app/jobs/maintenance.py 共用扫描编排，脚本保留原命令；tasks 注册维护任务，部分错误抛异常，关闭开关后旧消息不执行。worker 增加 --maintenance，普通解析与维护进程使用独立队列和节点名；新增 beat.py，runtime 状态/pid 已忽略。调度/扫描/事务/任务入口/心跳共24项模拟测试通过，Ruff及入口help通过。未启动Beat或Worker，真实定时消息消费待用户确认。启动与配置见 docs/background-jobs.md。下一步失败重试与页面任务状态展示；P4约80%，不将定时配置测试当作跨进程验收。
- 用户执行 expire_parse_jobs --dry-run 与实际命令均返回候选 0、异常 0，说明当前无匹配候选，不是有超时数据时收尾成功的证明。新增 check_parse_expiry_database.py，18 项真实 PostgreSQL 断言，保存点最终回滚；覆盖旧心跳/null回退、恢复心跳、旧轮次/错空间、状态同步/进度保留、重复收尾、迟到心跳/完成、版本冲突回滚、先完成后拒绝超时。是顺序交错测试，不是多连接并发压测。助手仅运行 Ruff/导入，通过；等待用户执行 uv run python -X utf8 -m tests.check_parse_expiry_database。通过后再接 Beat，未自动扫描。
- expire_parse_job 已保存。新增 check_parse_expiry/check_parse_expiry_scan 共 8 项模拟事务和扫描测试通过；新增 scripts/expire_parse_jobs.py 手动入口，默认无心跳 1800 秒、最小 600 秒，支持 --dry-run/--limit；先关闭查询会话，再逐任务独立事务收尾，固定扫描 cutoff，错误继续统计并非零退出。Ruff 与 --help 通过，未扫描或修改真实数据库；实际条件更新竞态/回滚仍待数据库验收。不重新入队、不接 Beat。SDK 阻塞上传下载缺心跳，默认阈值只是保守开发起点，不能宣称严格任务总时限。用户下一步可先 dry-run 查看候选。
- fail_stale_parse_job 仓储已保存，Ruff/SQL PostgreSQL 方言编译通过，不代表数据库行为验收。下一手写业务 expire_parse_job：独立事务查任务，调用带 cutoff/attempt 的超时条件更新，失败直接 False；成功后按任务实际 version_id 标记文档版本 failed，版本更新失败抛异常回滚。尚未保存，之后补事务及真实数据库恢复心跳/迟到完成/旧轮次测试，再接扫描脚本和 Beat。
- list_stale_parse_jobs 已保存，Ruff 与 PostgreSQL 方言 SQL 编译通过，未连接真实数据库。下一手写 fail_stale_parse_job 仓储条件更新：限定空间/任务/类型/running/attempt，并在 UPDATE 中再次检查 coalesce(heartbeat_at, updated_at)<=cutoff，成功设 failed/error_code=parse_timeout，保留进度，返回 bool，不提交。尚未保存；后续在业务事务中同步版本 failed，条件更新失败不改版本，再补实际数据库竞态场景测试。
- tasks.py 原新旧 parse_document_task 重复注册已机械补正，保留带心跳新版；入口测试验证 UUID、回调携带正确空间/任务/attempt、非法编号不创建会话、异常传播和注册。心跳/runner/解析入口/SDK/轮询共 42 项测试通过。需重启现有 Worker 才加载新版；未宣称真实数据库心跳已验收。下一手写仓储 list_stale_parse_jobs：按带时区 cutoff 查询有效 running 解析任务，心跳空时以 updated_at 兜底，过滤有效空间/文档/版本和未关联产物，稳定排序限批量。只是候选查询，后续失败更新必须再次原子检查 attempt/status/cutoff，避免误伤刚恢复心跳的任务；尚未保存。
- run_parse_job 心跳回调已保存，runner 新增绑定实际 attempt、读前/存前失效、心跳数据库异常测试；与心跳/入口/轮询/SDK 共 38 项模拟及临时文件测试通过。下一手写 tasks.parse_document_task：先将字符串编号转 UUID，构造 heartbeat(attempt) 调用 send_parse_job_heartbeat，再传入 run_parse_job；尚未保存。后续同步入口测试并验收真实 Worker。SDK 阻塞上传下载期间无周期心跳；超时恢复仍待实现。
- parse_document 可选 heartbeat 已保存，入口测试同步 heartbeat=None 并增加回调透传、不在入口调用的检查；入口/SDK/轮询/runner 共 28 项通过，无真实云端或数据库。下一手写 run_parse_job 增加 heartbeat: Callable[[int], bool] | None，在解析前构造零参 pulse 绑定领取的 attempt，透传给 parse_document，产物保存前再检查执行权；失效返回 False 不保存。尚未保存。之后 tasks 用 partial 绑定独立会话心跳的空间/任务编号，仍未实际心跳接通。
- parse_pdf 已改为 submit + wait_for_parse_result。SDK 适配测试同步替换 extract 模拟，增加心跳透传和失效禁止上传；适配/轮询/入口/心跳共 24 项模拟测试通过，无云端调用。下一手写步骤 parser.parse_document 增加 keyword-only heartbeat 可选回调，仅透传到 PDF 分支；尚未保存，入口测试需要下一轮同步 kwargs 断言。随后 run_parse_job 接收带 attempt 的回调，再由 tasks 传独立会话心跳，当前尚未实现 Worker 实际心跳。
- wait_for_parse_result 已保存，新增 check_mineru_polling 7 项虚拟时间测试通过（空/处理中、截止时限、迟到结果、失败/多结果、查询前后执行权丢失、数据库异常）。轮询配置已归回 MinerU 分组，示例 .env 同步。下一手写步骤：parse_pdf 增加可选 heartbeat 回调，extract 替换为 submit + wait_for_parse_result；尚未保存，因此旧 SDK 适配测试仍基于 extract，接入后同步修改；Worker 尚未传回调，尚无实际轮询心跳。
- send_parse_job_heartbeat 已保存，扩展心跳测试为 6 项（含独立会话创建和异常关闭）并通过。SDK extract 不提供心跳回调，下一手写步骤新增 wait_for_parse_result（SDK get_batch 轮询，可选 heartbeat 回调、等待上限、空列表等待、失败拒绝），轮询间隔重新以实际使用的 Settings 字段配置；尚未保存，parse_pdf 仍使用 extract。心跳只覆盖轮询检查点，SDK 上传/下载阻塞期间无法保证周期；后续超时策略必须考虑该边界，不宣称已实现严格总时限或全流程周期心跳。
- refresh_parse_job_heartbeat 已保存。新增 check_parse_heartbeat 事务模拟测试：True/False、默认/显式进度、仓储异常及提交失败；不连接数据库。下一手写步骤在 tasks.py 定义普通函数 send_parse_job_heartbeat，内部每次创建独立 SessionLocal 并调用短事务业务；不加 Celery 装饰器。之后再连接定时执行，当前尚无周期心跳；预览数据库测试仍未收到通过反馈。
- 开始心跳：仓储 heartbeat_parse_job 已存在，按空间、parse_document、running、attempt 条件更新，进度只增不减。下一手写步骤在 processing.py 增加 refresh_parse_job_heartbeat 的短事务封装，默认 progress=0（仅续心跳，不虚构完成比例），提交成功后返回 bool。函数尚未保存。后续长调用期间心跳须使用独立 Session，不能跨线程共享当前 Session；单次调用不等于定时心跳，SDK 阻塞上传/下载仍需生命周期管理与有界运行策略。
- 用户确认预览界面效果可用；未额外提供 Worker 日志，不推断全链路已验收。新增 tests/check_document_preview_database.py：真实 PostgreSQL 查询、临时解析文件，认证身份替换（不接 Redis/MinerU），覆盖共享/内部权限、跨空间/知识库/文档版本、删除/归档、版本排序、未就绪、损坏内容、no-store、回滚与临时目录清理。助手仅运行 Ruff 和模块导入，通过，数据库执行等待用户。运行 uv run python -X utf8 -m tests.check_document_preview_database。通过后接任务心跳/超时恢复，发布仍需索引就绪策略，不能将纯解析直接标为可检索发布。
- 前端类型与请求函数已由用户保存。助手实现 DocumentPreviewDialog.vue：版本选择、正文加载、刷新/重试、迟到响应隔离，使用 markdown-it（HTML 关闭，外部图片暂不加载），正文滚动、表格/代码块样式；DocumentsView 添加预览操作，切换空间/知识库关闭预览；AppDialog 增加可选 wide，仅预览使用。新增 check_document_preview_browser.py，使用系统 Edge 与模拟 API 验证桌面/390px 窄屏、版本选择、Markdown/表格、HTML 不执行、409 清除旧正文及重试、关闭和无页面异常；截图已复核，保存在被忽略的 backend/test-artifacts。pnpm 构建通过；真实业务库与 MinerU 未在本轮调用，实际上传文档的预览待用户验收。依赖由 pnpm 锁定。下一步先页面预览验收，再补真实数据库预览/版本权限测试；发布、Worker 心跳/超时恢复仍未实现。
- 版本列表 API 已保存，扩充 HTTP 测试覆盖列表成功/参数传递/no-store、404、未登录；预览+版本业务+HTTP+存储共 25 项测试通过（模拟依赖，不是真实数据库集成）。下一手写前端步骤：types/document.ts 追加 ParsedBlock/ParsedDocument/DocumentPreviewResponse，api/documents.ts 追加 listDocumentVersions/getDocumentPreview；尚未保存。之后助手实现 Vue 预览弹窗和文档列表入口，使用 Markdown 库；当前未安装预览依赖或实现弹窗。
- 版本列表业务已保存，新增 check_document_versions_service 6 项模拟测试，通过；与预览业务共 12 项通过，覆盖响应隐藏存储字段、空列表、外部用户、内部知识库、管理员访问、文档缺失/错配。尚未真实数据库验收。下一手写步骤 documents.py GET /{document_id}/versions，响应 list[DocumentVersionRead]、no-store；尚未保存。后续补 API 测试与前端版本选择/Markdown 预览弹窗。
- list_document_versions 仓储查询已保存核对（空间/文档/未删除过滤，created_at+id 倒序，最多 100）。下一手写步骤 document service 的 list_document_versions：独立事务检查成员、知识库可见性、文档归属，转换为 list[DocumentVersionRead]；不返回存储标识。代码尚未保存，下一轮补业务测试与 GET 版本列表 API。
- 预览 GET API 已保存，新增 check_document_preview_api（成功/no-store/身份编号传递、404/409、未登录、非法编号），与业务/存储共 16 个模拟/临时文件测试通过，Ruff 通过。API 测试替换认证和数据库，不代表真实 Redis/数据库验收。前端列表只有 active_version_id（已发布版本）不能用作未发布预览版本；下一手写步骤仓储 list_document_versions，限定空间/文档、未删除，稳定排序最多 100 条；之后补权限业务/API，让前端取得准确版本编号。查询尚未保存。
- get_document_preview 已保存，6 项模拟业务测试通过（成功、空间拒绝、内部知识库、文档/版本错配、未就绪、损坏产物），文件读取时事务已退出；不是数据库集成验收。已补集中异常映射：DocumentNotFoundError→404，DocumentPreviewNotReadyError→409，no-store。认证 get_current_user 的独立事务已核对结束后再进入业务。下一手写步骤 documents.py 的 GET /{document_id}/versions/{version_id}/preview，返回 DocumentPreviewResponse 并设置 no-store，尚未保存。前端还没有版本查询或预览入口，后续补齐，不视为预览功能完成。
- 预览领域异常已保存。下一手写步骤提供 document service 的 get_document_preview：独立短事务内检查成员、知识库可见性、文档/版本归属及产物可用性，拷贝 filename/object_key/parser_version，退出事务后读取并校验 ParsedDocument，解析器版本不一致按存储错误处理。代码尚未保存或测试；函数要求调用时 Session 无已有事务，API 接入前核对依赖。真实 PDF Worker 完成仍未确认。
- DocumentPreviewResponse 已保存核对。预览查询复用 get_document_by_id/get_document_version，业务层必须额外核对 knowledge_base_id 和 version.document_id，不新增重复仓储函数。下一手写步骤添加 DocumentNotFoundError、DocumentPreviewNotReadyError 两个领域异常，分别用于不可访问文档/版本及尚无解析产物；后续集中映射 404/409。异常代码尚未保存，权限业务/API 尚未实现。
- read_parsed_content 与 max_parsed_bytes 已保存，新增 check_read_parsed_content，6 个临时文件测试通过（边界大小、空/超大、缺失/目录、非法标识、打开错误、模拟路径越界），Ruff 通过。下一手写步骤先定义 DocumentPreviewResponse（文档编号、版本编号、文件名、ParsedDocument），不返回存储路径；随后补权限业务与 API，当前尚未实现预览接口。
- 开始预览的手写步骤：先在 Settings 增加 max_parsed_bytes（默认 20 MiB），storage.py 增加受限 read_parsed_content，严格限定 parsed/{version}/{artifact}.json、根目录内普通文件、非空且不超限。代码仅提供，尚未保存或测试；下一步补临时文件测试，再做权限业务/API。用户已反馈页面上传 PDF，但尚未确认 Worker completed=True，真实解析仍待验收。
- 新增 scripts/check_mineru_live.py，用户可指定 PDF 手动验证真实云端解析；受限读取、不打印正文、不写数据库，真实调用尚未执行。助手仅校验 Ruff 与 --help。下一验收先单独验证 MinerU，再通过页面上传观察 Worker 完成；两者通过后再进入预览等后续手写功能。P4 约 70% 为功能量估算，不能作为上线验收比例。
- 2026-11-29 用户授权整理已完成功能，未完成部分由用户继续。已添加 @vueuse/core 15.1.0（沿用 pnpm 锁文件），useCountdown 改用 useIntervalFn，保留截止时间算法并拒绝负数/非有限秒数；UserMenu、AppSelect、DocumentsView 的事件改用 useEventListener 自动清理，保留键盘操作、离页保护和样式。Settings/.env.example/本地 .env 删除未生效的 MinerU 单次超时和轮询间隔配置，仅保留 SDK 轮询等待上限；无引用上传凭证已由用户清理。本轮未实现切分、向量调用、检索、预览或 Agent。验证：18 个 SDK/分流/解析流程模拟测试、Ruff、实际 Settings 加载、前端 TypeScript/Vite 构建均通过；新增 frontend/scripts/check-countdown.mjs 验证时间跳跃、重启、停止、非法输入与作用域清理。未执行数据库回归或真实云端解析，未提交 Git。结构说明见 architecture.md“已完成功能的库复用约定”。
- PDF 分支已保存，已更新 check_parser_dispatch 为 SDK 分流模拟测试。MinerU 适配、统一入口和解析流程共 18 个测试通过，Ruff 通过；不访问云端/数据库，不代表真实 PDF 或跨进程验收。下一手写清理：移除 rag/schemas.py 无引用的 MineruUploadTicket 及 AnyHttpUrl 导入。请求超时/轮询间隔两项配置尚未通过 SDK 生效，后续清理或替换；Worker 心跳、SDK 下载资源上限仍待完成。
- parse_pdf 已保存，旧 HTTP 测试已替换为 SDK 模拟验证（成功正文、失败/空结果、异常脱敏、输入限制、临时目录清理）。下一手写步骤：parser.py 导入 parse_pdf，PDF 分支调用 parse_pdf(content)；尚未接入，旧入口测试随后同步更新，禁止旧测试误发云端请求。
- 2026-11-29 核对已安装 mineru-open-sdk 源码：extract 支持本地文件、model 和 timeout；timeout 只限制轮询，不是整个上传下载的总时限。失败结果仍须检查 state；当前公共构造函数不接受请求超时或轮询间隔。下一手写步骤用 parse_pdf(content) 封装 SDK，以临时 .pdf 衔接已有 bytes 输入，转换 ParsedDocument；尚未保存，旧 HTTP 测试待替换。SDK 当前整包下载并解压结果，资源上限与 Worker 心跳仍是上线前待处理项，不能宣称已完成生产接入。
- 2026-11-29 request_upload_ticket 已保存，补正 rsplit→rstrip、遗漏业务 code 校验、异常正文泄露；Ruff 与新增 check_mineru_client 的 4 个模拟 HTTP 测试通过，未访问云端。下一手写步骤 upload_pdf(ticket, content)：检查空文件/大小、使用独立客户端 PUT 原始字节到签名地址，不携带 API Token，不自动跟随重定向；该上传函数尚未保存。
- MineruUploadTicket 已保存核对。下一手写步骤：安装 httpx 并新增 rag/mineru_client.py 的 request_upload_ticket，按官方 /file-urls/batch 申请单文件上传凭证，检查 HTTP/业务码/响应结构，统一转换为 DocumentParseError，避免输出 Token 或签名地址。仅提供代码，尚未保存或执行云端请求。
- 恢复学习：下一手写步骤为 rag/schemas.py 的 MineruUploadTicket，表示单文件上传申请返回的批次编号和临时上传地址；尚未保存。后续实现申请上传、文件上传、状态轮询、受限下载和结果转换。Milvus 当前仍未运行，不阻塞 PDF 解析开发。按用户最新要求，Embedding 支持百炼或 Ollama，覆盖共享记忆中的早期“仅云端”约定。
- 2026-11-28 再次执行 Milvus 安装：使用项目绝对路径，Compose 校验通过；镜像部分下载后持续无进展，重新拉取仍未完成，已停止本轮拉取。当前只有 Redis 容器运行（PING 返回 PONG），etcd 镜像已就绪，Milvus/MinIO 尚未下载完成，未创建 Milvus 容器。另核实 PostgreSQL 实际为本机 postgresql-x64-12 Windows 服务，postgres 进程监听 5432；未迁移、未替换数据库。部署 README 已补充任意目录可用的绝对路径命令。后续先排查 Docker Desktop 下载网络，再启动并验证 Milvus 健康接口。
- 用户授权安装 Milvus。已核对 Docker Linux 引擎、约 8 GB 内存、19530/9091 无占用；创建 deploy/milvus/compose.yaml 与 README，基于官方 v3.0.5，命名卷持久化且只映射本机端口。Compose 校验通过；etcd 镜像已下载，但 Milvus/MinIO 拉取多次被 Docker Hub token 请求 EOF 阻断。已停止本次下载，没有运行中的 Milvus 容器，不能宣称安装成功。宿主机访问认证接口 HTTP 200，Docker daemon 访问仍失败；待检查 Docker Desktop 的网络/代理后重试 compose up -d。未修改全局 Docker 配置或现有 Redis。
- 用户要求同步补 Milvus 配置：Settings/.env/.env.example 新增 URI=http://localhost:19530、SecretStr token、database=default、collection_prefix=productdesk_chunks、timeout=10。配置检查通过；docker ps 仅见 Redis，未见运行中的 Milvus 容器。未部署、未安装 SDK、未创建集合，后续按 embedding_profile 区分模型向量，不能混用同维不同模型数据。
- 用户明确允许 Ollama Embedding，取代此前“仅云端向量”的限制。读取本机 ollama list，已填对话 qwen3.5:4b、向量 qwen3-embedding:0.6b；本地 /api/show 确认 embedding 能力及 1024 维。新增独立 embedding_provider/llm_provider（bailian|ollama），目前默认 bailian；Ollama 配置就绪但调用客户端尚未实现。ollama list 在 Windows 自动启动了本地服务，未下载模型或执行推理。Settings 检查通过。
- 用户要求直接填写阿里云地址并增加 Ollama：已核对官方 Base URL 总览，.env/.env.example 的 Embedding 与 LLM 地址设为北京共享地址 https://dashscope.aliyuncs.com/compatible-mode/v1（目前仍可用，需北京地域 Key）。新增独立 Ollama 配置 http://localhost:11434/v1、占位密钥 ollama、模型名留空、超时 120 秒，Settings 同步。只读探测本地 tags 接口未连通，未启动服务或下载模型；没有切换云端 Embedding。配置检查通过，客户端仍未接入。
- 用户要求提前配置 Embedding 和大模型：已同步 Settings、本地 .env 和 .env.example，保留既有键值；新增独立地址/SecretStr 密钥/模型/超时，Embedding 默认 text-embedding-v4、1024 维、批量 10，LLM 默认 qwen-plus、最大生成 2048 token。默认值为可调起点，不代表用户已最终选型；地域与业务空间未确认，地址和新密钥留空。配置加载与 Ruff 检查通过，未调用任何模型；尚未实现客户端或 Milvus 接入。
- 用户确认上传成功，尚未明确反馈 Worker completed=True；不视作跨进程解析验收。开始 MinerU 配置准备，核对官方 https://mineru.net/doc/docs/index_en/ 的本地文件批量上传接口；流程为申请上传链接、PUT 文件、查询批次结果。已追加 .env.example 非敏感配置，Settings 字段待手写；未读取真实 Token、未调用云端解析。后续需处理下载大小限制、ZIP 安全读取、轮询时限及任务心跳。
- 用户反馈 51 项解析事务/文件闭环数据库测试通过。新增 tests/fixtures/parse-smoke.txt 用于真实 API→队列→Worker 验收；下一步用户启动 Worker 后通过页面上传该 TXT，观察 knowledge.parse_document 的完成日志。当前前端尚无任务轮询，不能用上传提示代替解析成功。尚未实际验收跨进程消费，PDF/MinerU 仍未接入。
- check_parse_processing 扩展至 51 项，增加真实 TXT 文件+LangChain+产物 JSON+数据库状态的闭环，以及无效编码失败、重复执行、事务释放和临时文件清理；不发送队列消息，不访问云服务。助手只做格式/静态/导入验证，通过，数据库实测等待用户运行。Celery 跨进程消费仍未实际验收，不能以该测试替代。
- list_queued_parse_jobs 已保存，新增手动补投入口 scripts/redispatch_parse_jobs.py，支持 --dry-run/--min-age-seconds/--limit，查询会话关闭后发送，发送失败继续统计且退出码为 1。4 项模拟测试通过及 --help 检查完成，未实际查询业务数据库或发送队列消息。默认补投 300 秒前的最多 100 条，尚无自动调度、投递冷却或运行中任务超时恢复；不要高频循环补投。
- 下一手写步骤 list_queued_parse_jobs：内部恢复用途，按带时区 cutoff 查询旧 queued 解析任务，校验有效空间/文档/版本归属，按创建时间和编号稳定排序并限制批量大小。只查不领取，不恢复 running/failed；补投可能重复发送，最终仍依赖 Worker 原子领取。尚未保存和测试。
- 上传后的首次入队调用已保存，确认位于 session.begin 之外。上传 service/API 测试已模拟 enqueue_parse_job，避免向真实队列发送测试数据；service 测试新增正确编号、失败不发送、队列不可用仍返回成功、保留版本/文件/queued 任务断言。格式及静态检查通过，service 测试导入通过；数据库/Redis 回归待用户运行。尚无自动补投，下一步补 queued 任务恢复投递。
- dispatch.enqueue_parse_job 已保存核对。下一手写步骤：upload_document 事务提交后发送消息；发送异常记录日志并仍返回已提交的上传结果，保留 queued 任务及文件。此为首次发送，尚无 queued 补投机制，不能宣称最终可靠投递。接入后更新上传测试隔离消息发送，再实现补投。
- Celery 解析入口已保存；修正空间编号误用 job_id，函数统一名 parse_document_task，注册名保持 knowledge.parse_document。新增 check_parse_task.py，4 个入口测试通过（独立编号、非法编号、异常及会话关闭、任务注册），不连接队列或数据库。下一步上传提交后的入队与入队失败补偿，尚未自动触发解析。
- run_parse_job 已保存。新增 check_parse_runner.py，9 项本地流程测试通过：真实临时文件与文本解析，数据库函数模拟；覆盖成功、未领取、执行权失效、读取/解析/保存失败、拒绝完成时仅清理本次产物、提交异常保留产物、清理异常传播。不等于完整数据库或 Celery 集成验证。下一步注册 Celery 解析任务；39 项数据库测试仍待明确反馈。
- 下一手写步骤 run_parse_job：在 processing.py 串联领取、读取输入、事务外读取/解析/保存、完成事务；仅捕获已知解析/存储错误并同步失败后重新抛出。最终完成提交异常时保留产物，明确返回 False 才清理本次独立产物。尚未保存或接入 Celery；39 项数据库测试尚未收到明确通过反馈。
- ParseJobInput/get_parse_job_input 已保存核对。check_parse_processing 扩展至 39 项，新增输入归属、原文件信息、会话关闭后可用、只读字段、错误空间/不存在任务/旧轮次/已完成拒绝及异常事务释放。格式、静态和导入检查通过；新增数据库验证待用户运行。下一步连接事务外的文件读取、解析、产物保存及完成/失败收尾。
- get_document_by_id 已保存核对。下一手写步骤：在 processing.py 新增只读 ParseJobInput 数据类及 get_parse_job_input，短事务内校验任务类型/running/attempt、版本 parsing/无产物、有效文档，返回普通字段快照供事务外读取解析。读取检查不代替最终 attempt 条件写入；尚未保存或测试。
- parser.py 已保存；修正 TXT/MD 扩展名缺少点的问题，PDF 提示明确为 MinerU 尚未接入。新增 check_parser_dispatch.py，10 项本地测试通过（大小写、正文保留、PDF/未知格式分流、错误传播），未调用云服务。下一手写步骤 get_document_by_id：按空间读取未删除文档，供 Worker 取得原文件名以选择解析器。
- 按实际文件生成 docs/directory-tree.md，可复制前后端完整源码目录（排除依赖、缓存、构建产物和包标记）。下一手写步骤提供 rag/parser.py 解析入口，TXT/MD 调用现有 LangChain 文本解析器，PDF 明确报未接入 MinerU；入口尚未保存，不代表 PDF 支持完成。30 项解析事务测试仍待用户反馈。
- 失败收尾函数已保存核对，check_parse_processing 扩展至 30 项：新增成功后迟到通知、旧轮次、错误空间、非法错误标识、保留进度、重复通知及版本拒绝更新时完整回滚。助手完成格式、静态与导入检查；新增数据库断言待用户运行。原 15 项已由用户反馈通过。下一步实际解析流程，不将当前单连接保存点测试描述为并发测试。
- 用户反馈 check_parse_processing 的 15 项数据库测试通过，开始/完成解析的事务边界已验证。下一步补 mark_document_parse_failed 和业务 fail_parse_job，要求当前 attempt 条件更新任务后，同一事务将 parsing 且无产物的版本标记 failed；尚未保存和验证。之后接实际解析与 Worker。
- 用户授权补正：删除重复 mark_document_parsing，补齐 services/processing.py 的 start_parse_job。新增 tests/check_parse_processing.py（15 项 PostgreSQL 保存点验证，最终回滚），覆盖领取、状态同步、重复调用、错误轮次/空间和两种失败回滚。助手仅运行 Ruff 与导入检查，通过；数据库测试等待用户运行。下一步再接读取、解析、产物保存和 Worker。
- complete_parse_job 已保存并核对，尚未数据库验证。下一手写步骤：仓储 mark_document_parsing（uploaded → parsing，限定空间、有效文档及无产物），业务 start_parse_job 在同一事务领取任务并转换版本状态，成功返回捕获的 attempt 整数，避免提交后读取过期 ORM 对象触发新事务。尚未实现自动重试或 Worker 调度。
- 下一手写步骤：新增 modules/knowledge/services/processing.py 的 complete_parse_job，使用独立且尚未开启事务的 Session；先按空间取得任务，再用 attempt 条件完成任务，最后关联任务实际指向的文档版本。关联失败抛异常并回滚整个事务；旧轮次返回 False。该步骤尚未保存或测试，后续还需开始解析状态转换和 Worker 编排。
- 统一代码风格：后端 app/tests/migrations 使用 Ruff、前端 src 使用 Prettier，目标行宽 120；规则见 code-style.md，含中文注释、字段单位及命名约定。已补当前解析模型和仓储注释，修正 attach_parsed_content 的状态、缺失赋值和执行参数；移除旧迁移 5f4781f58ec3 中覆盖正确实现的重复 downgrade。Ruff、前端格式/构建、解析及文件读写 56 项本地测试通过；结果关联 SQL 编译和 API/Worker 导入通过。未运行数据库迁移或数据库回归；全项目字段含义尚未逐项语义审查。
- get_document_version 已核对保存，限定空间并排除已删除文档。下一手写步骤为 attach_parsed_content：仅为 parsing 且未关联产物的版本记录结果位置，不发布或标记 ready。后续业务层必须先用 succeed_parse_job 的 attempt 条件更新锁定当前任务，再在同一事务关联产物；关联失败必须回滚任务状态，不能单独调用就宣称并发保护完整。
- save_parsed_content、delete_parsed_content 已保存；check_parsed_storage.py 的 17 项临时目录测试由助手实测通过，覆盖独立产物、禁止覆盖、残缺文件清理及删除边界。下一步先补按空间查询有效文档版本，再接解析结果更新与 Worker；尚未连接 Worker。解析结果字段迁移文件已核对，数据库升级结果待确认。
- read_upload 已保存，补正路径检查缺少冒号的语法错误；新增 check_read_upload.py，18 项临时目录检查通过，覆盖内容/大小边界、非法标识、文件缺失、目录、打开失败和解析后越界。路径越界采用模拟 resolve 验证，未声称完成真实符号链接竞争测试。下一步保存解析结果并连接 Worker。
- 用户明确技术路线：LangChain 文本加载/后续切分，MinerU PDF 解析，阿里云百炼云端 Embedding，Milvus 向量库。Embedding 模型、地域、维度及 Milvus 部署方式尚未确定；接入前核验官方接口，不静默改用本地模型或其他向量库。
- TXT/Markdown 自定义 LangChain BaseLoader 已保存，统一转换为 ParsedDocument；新增 check_text_parser.py，21 项本地检查通过，不调用外部服务。下一步受限读取已存储原文件、保存解析产物及 Worker 编排；尚未执行真实文档任务。
- P5 实施约束：百炼凭据仅由环境配置读取；批量请求、超时、限流退避与重试上限；embedding_profile 记录供应商/模型/维度，变更配置触发新版本重建索引；Milvus 写入用稳定块编号幂等处理，检索强制空间及可见文档过滤；发布前核对索引就绪，不把解析成功当作可检索。详细参数接入时再定。
- 用户确认任务领取与状态流转测试通过（本轮反馈）；下一步实现 TXT/Markdown 解析能力与结果存储，再连接 Worker 执行。尚无实际解析完成证据。
- 心跳、成功、失败仓储函数已保存，均限制 running 状态及当前 attempt；测试 check_job_claim.py 已扩展进度边界/不倒退、空间与执行轮次隔离、终态保护、回滚及模拟旧执行者拒绝。导入与三条 PostgreSQL 更新语句编译通过，真实状态流转及并发测试待用户运行；超时恢复和实际解析仍未接入。
- 最新目录按用户参考图调整：数据库在 db/{base,session,model_registry}.py；邮件和存储在 integrations；Celery 和 Worker 在 jobs，启动命令改为 uv run python -m app.jobs.worker。业务异常归各 modules/*/exceptions.py，共享层仅保留异常基类。模型统一注册；旧目录记录由本条及 architecture.md 取代。应用/测试导入、API 与模型字段快照比对、日志与 80 项文件处理检查通过；未执行真实数据库回归。


- 已接入 core/logging.py 统一日志：API 请求编号/模板路由/耗时、异常堆栈、上传提交和清理失败、任务领取 DEBUG 与 Celery 失败事件。默认控制台，可由 LOG_TO_FILE 开启按进程大小轮转；配置已加入 .env/.env.example，日志目录忽略提交。纯本地日志检查通过（上下文、脱敏、异常、重复初始化、轮转），未启动实际 Worker 验证。每进程保留份数不等于按日期保留，重启后旧进程文件需部署侧清理。


- 用户确认将 exceptions 归入共享层，现为 app/common/exceptions；所有应用和测试引用同步，异常仍按业务分类，HTTP 转换留在 common/web。

- 用户要求新增共享层，已迁移 app/utils → app/common/utils、app/web → app/common/web、app/api/dependencies.py → app/common/web/dependencies.py；应用、测试和 mock 引用同步。core、exceptions、modules 保持原职责。路径工具层级修正，项目根目录保持一致；OpenAPI 前后相同，109 个应用模块导入通过。旧阶段路径属于历史记录，以 architecture.md 为准。

- 用户反馈上传与任务联动测试、Celery 队列测试通过。Celery 配置实际文件为 app/core/celery.py，Worker 入口 app/worker.py；解析任务尚未派发。
- claim_parse_job 原子领取函数已保存；新增 tests/check_job_claim.py，覆盖状态限制、回滚再领取、双连接并发仅一次成功及随机记录清理。导入和 PostgreSQL SQL 编译通过，真实数据库测试待用户执行。任务超时恢复和执行者隔离仍待实现。
- 上传已在同一事务中创建解析任务，响应新增 job；移除重复的 DocumentUploadResponse 旧定义。上传业务/API 测试已补任务关联、排队状态、任务写入失败整笔回滚和上传后查询任务；导入与 OpenAPI 检查通过，真实数据库/Redis 测试待用户运行。尚未派发 Celery 任务。
- 分页统一为 TablePagination.vue：产品、知识库、文档复用同一组件。知识库使用已有全量接口做每页 10 条前端分页，文档和产品仍使用后端分页；知识库及文档空列表保留表头。构建、分页切换/边界和空列表手机布局检查通过。
- 表格布局已统一：产品、知识库、文档共用 frontend/src/styles/tables.css；容器占满剩余高度，表头吸顶、分页固定，中间数据区独立滚动，窄屏内部横向滚动；滚动条使用主题色。构建及模拟接口桌面/手机滚动、少量/空数据、上传弹窗回归通过。
- 当前步骤：Job 模型已保存，Alembic 已注册；ae690e5d81ff_create_jobs.py 已检查，仅新增任务表及索引、约束。数据库 upgrade head 是否执行成功尚未收到确认，不将迁移文件存在视为建表成功。
- 任务仓储、响应 Schema、查询业务与 GET /workspaces/{workspace_id}/jobs/{job_id} 已保存并注册；检查成员身份、知识库可见范围、跨空间关联和已删除文档，任务不可访问返回 404。
- tests/check_job_api.py 已创建，导入、路由和异常注册检查通过；真实数据库/Redis 测试待用户运行，不计为已通过。
- 下一步：运行任务查询测试，然后上传创建任务、Celery Worker、TXT/Markdown 解析、MinerU PDF 适配、Vue 进度和解析预览，最后回归验收。
- 已有验收：上传业务、上传 API、列表 API 由用户反馈通过；Vue 构建和模拟接口浏览器检查通过。真实上传界面联调、目录重构后的真实数据库回归仍需确认。
- P4 尚余约 55%，只是功能工作量估算，不代表工时或测试通过率。解析成功不等于索引完成或发布；向量化与检索属于 P5。
- 以下阶段日志为历史记录；其中“下一步”、旧目录和待办不能覆盖本节及当前代码。恢复任务只先读本节、当前进度表和相关代码，按需查历史。

## 对原方案的已确认调整

- 登录会话期限由原方案 7 天调整为用户要求的 30 天，配置项为 `PRODUCTDESK_SESSION_TTL_SECONDS`。
- P2 扩展了密码登录、首次设置密码、重置密码、三次失败后滑块验证。
- 现有认证路由保持实际实现，不为匹配早期草案中的命名重新改动。
- 环境配置以 `backend/.env.example` 为可提交模板；真实凭据仅在本机 `.env`。
- 自建拼图仅作补充防护，不宣称达到专业反机器人服务的能力。

## P3 目标与边界

同一个账号可以加入多个工作空间。每个空间有自己的成员角色和产品，当前登录身份不等于具备任意空间权限。

P3 包含创建/列出空间、成员邀请与接受、角色调整和移除、空间切换、产品隔离。暂不实现平台管理员后台、文档权限、RAG 和 Agent；后续模块必须沿用空间隔离边界。

### 数据关系

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : joins
    WORKSPACES ||--o{ MEMBERSHIPS : contains
    WORKSPACES ||--o{ PRODUCTS : owns
    WORKSPACES ||--o{ INVITATIONS : invites
```

| 表 | 核心字段 | 约束与用途 |
| --- | --- | --- |
| users（已有） | id、email、status | 全平台登录身份；不把团队角色放在用户表 |
| workspaces（待建） | id、name、owner_id、status、created_at、updated_at | owner_id 引用用户；首版一个所有者 |
| memberships（待建） | workspace_id、user_id、role、status、created_at | 空间与用户联合唯一；按 user_id 查询加入的空间 |
| products（待改） | 原字段 + workspace_id | 最终非空外键；SKU 从全局唯一改为 workspace_id + sku 联合唯一 |
| invitations（待建） | id、workspace_id、email、role、token_digest、expires_at、accepted_at、invited_by | 邀请凭证存摘要；有效期、邮箱匹配、一次性接受 |

首版角色拟定为 owner、admin、member，状态为 active/removed；空间状态为 active/archived。
创建空间与创建 owner 成员记录在同一事务完成。owner_id 与 owner 成员必须一致；首版不提供所有权转移，禁止移除、降级所有者。不要只靠页面隐藏按钮维护约束。

### 权限规则

| 操作 | member | admin | owner |
| --- | --- | --- | --- |
| 查看本空间产品 | 允许 | 允许 | 允许 |
| 新增、修改、归档产品 | 拒绝 | 允许 | 允许 |
| 成员管理页面 | 拒绝 | 允许 | 允许 |
| 邀请普通成员 / 移除普通成员 | 拒绝 | 允许 | 允许 |
| 授予或撤销管理员角色 | 拒绝 | 拒绝 | 允许 |
| 移除或降级 owner | 拒绝 | 拒绝 | 首版拒绝 |

邀请接受必须由与受邀邮箱一致的已登录用户执行，不允许通过填写任意 user_id 加入空间。重复或并发接受不能生成重复成员。

### API 与前端方向

API 以 `/api/v1` 为前缀：

- `POST /workspaces`：创建空间及所有者成员。
- `GET /workspaces`：只返回当前用户可访问的空间。
- `GET /workspaces/{wid}/members`：成员管理列表。
- `POST /workspaces/{wid}/members`：按邮箱邀请。
- `PATCH / DELETE /workspaces/{wid}/members/{uid}`：角色变更或移除。
- `POST /invitations/{token}/accept`：接受邀请。
- 产品接口迁入 `/workspaces/{wid}/products`，其下详情、编辑、归档保持原有业务语义。

产品查询及修改必须同时限定 workspace_id 与产品 id；分页计数、SKU 冲突检查也必须带空间条件。
对非成员访问空间、跨空间资源返回统一 404；已是成员但操作权限不足返回 403。无登录仍返回 401。
旧的无空间产品入口必须关闭或改为拒绝访问，不能成为绕过权限的后门。

实际前端采用首次进入产品页时弹出创建空间窗口，产品页面为 `/w/:workspaceId/products`，成员管理采用产品工具栏弹窗；不另建 `/onboarding` 或成员管理路由，符合用户统一使用弹窗的要求。切换空间时清理旧列表、编辑状态与分页，防止旧请求覆盖新空间的数据。前端选择的 wid 仅是请求参数，授权由后端决定。

### 旧产品迁移策略

现有 products 没有创建者/空间信息，不能从数据推断归属。

1. 先创建工作空间与成员表。
2. 产品新增可空 workspace_id 作为迁移中间态。
3. 列出待迁移记录数量，由用户明确指定目标空间；迁移前备份，不默认把所有产品分配给第一个用户。
4. 显式回填并验证所有产品均有归属、目标空间成员正确、同空间 SKU 无冲突。
5. 添加非空、外键、联合唯一与必要索引，更新全部产品接口和测试。
6. 切换过程中保持本机开发状态；P3 未验收前不对外开放。

未获得旧数据归属决定之前，只推进不依赖它的模型和业务代码，不执行回填或清空数据。

## 实施顺序

| 小步 | 交付 | 验收 |
| --- | --- | --- |
| 3.1a | Workspace、Membership 模型及迁移 | 外键、角色/状态约束、成员唯一、索引；空库升级可复现 |
| 3.1b | 创建/列出空间接口 | 同事务建立 owner；只列自己的空间；失败不留半成品 |
| 3.2 | 空间成员依赖、角色权限 | 非成员拒绝；普通成员不能写；owner 受保护 |
| 3.3 | 产品归属迁移与全接口隔离 | 同空间 SKU 唯一；不同空间可同 SKU；乐观锁仍生效 |
| 3.4 | 邀请、角色调整、移除与前端切换 | 邀请邮箱一致且一次性；移除后已有会话下次请求立即拒绝 |
| 3.5 | 跨团队回归与开发文档更新 | 两个账号/两个空间相互隔离；同账号多空间正确切换 |

每个步骤单独验证，教学每轮优先 1–3 个业务文件；后端核心代码标明手敲位置，配置/样板代码可复制。前端直接修改按用户授权执行。

## 当前进度与下一步（2026-11-27 更新）

P3 已完成本机功能验收。用户明确反馈最后五项回归全部通过；此前并发测试和双账号联调按用户反馈记录通过，助手没有独立复验真实邮件操作。

- 已实现空间创建/切换、产品隔离、成员邀请/接受、角色修改、移除与对应前端。
- 最后回归涵盖产品验收、密码登录、密码重置、认证流程、人机验证；测试已适配空间路径和配置化 Cookie。
- 此结论限本机学习阶段，不代表生产部署、压力测试或安全审计完成。
- 下一阶段为 P4 文档处理；本轮未自动提交 Git。

## P3 验收清单

- [x] 两个账号分别创建空间，只能列出有成员关系的空间。
- [x] 替换 wid 或 pid 不能读取、编辑、归档另一个空间的产品。
- [x] 产品列表与总数均隔离；不同空间同 SKU 可创建，同空间重复被拒绝。
- [x] member 只读；admin/owner 可写；所有者不可被移除或降级。
- [x] 邀请过期、错误邮箱、重复消费和并发接受均正确处理。
- [x] 移除成员、改变角色后，不依赖重新登录即可按新权限执行。
- [x] CSRF、Cookie 会话、退出、密码重置与版本冲突回归通过。
- [x] 旧产品归属和迁移步骤有记录，不默默删除或错配数据。
- [x] 原无空间产品 API 无法绕过鉴权，前端切换没有旧数据残留。

## P3 联调进展补记

- 公共布局由 App.vue 组合 AppHeader、AppSidebar、AppContent；产品页面仅保留业务内容。页面路由表拆到 router/routes.ts，登录守卫保留在 router/index.ts，登录/重置密码使用独立布局。
- 新增/编辑产品、创建空间与归档确认均使用弹窗；成员列表接口已由用户编写，22 项测试脚本已提供，实际运行结果待确认。

- 数据库已只读核实处于 7a97bf2f6813，未归属产品为 0；用户报告产品空间隔离 27 项测试通过。
- Vue 已接入空间选择、创建及带空间编号的产品请求；用户菜单展示邮箱/编号并支持退出。
- 用户编写空间路由后，Vue 已联动 /w/:workspaceId/products，支持刷新保持、前进后退及不可访问提示。
- 前端构建与模拟接口浏览器检查通过；本轮路由改动的真实后端联调仍待用户验证。
- 成员邀请、角色调整、移除接口尚未完成。


### API 目录整理

接口集中到 app/api/routes；Cookie 与异常响应放入 app/web；配置、数据库和 Redis 连接移入 app/core。已同步测试和迁移脚本导入，接口定义及 .env 位置不变。数据库回归待用户运行。

### 邀请流程进展（2026-11-27）

- 用户已确认目录调整后的成员列表 22 项、产品隔离 27 项测试通过。
- 邀请表、创建/接受业务、发送邮件与接口已实现。用户确认创建业务 26 项、接受业务 25 项、发送邀请接口测试通过；接受邀请 API 的 28 项脚本已提供，尚未单独收到运行通过结果。
- 用户编写邀请 types/API；Vue 新增 InviteMemberDialog 和 InvitationAcceptView，产品工具栏可打开邀请弹窗。所有者可选择管理员，其他账号仅显示普通成员选项；最终授权由后端执行，普通成员发送会被拒绝。
- 前端邀请地址为 /invitations/:token，独立于工作台布局；打开不自动接受，必须点击确认。登录、首次设置密码及找回密码保留邀请返回地址，只接受白名单格式的站内邀请路径。
- 接受成功显示进入目标空间按钮；处理邮箱不匹配、失效、已是成员与不确定结果。邀请发送中禁止关闭弹窗、切换路由和退出，不自动重发。
- 前端构建、模拟接口浏览器检查通过：邀请发送/失败重试、角色选项、CSRF、登录返回、首次设置密码返回、找回密码往返、账号切换、成功/失效/冲突、手机布局，以及原产品布局和空间切换回归。已复核桌面邀请弹窗和手机接受页面截图。
- 该阶段没有发送真实邮件，也没有运行数据库测试；真实邮件到达、前后端完整联调、多连接并发仍待验收。成员角色修改、移除管理接口的后续状态见下方成员管理进展。


### 成员管理进展（2026-11-27）

- 成员角色 PATCH、移除 DELETE 的数据库操作、业务权限与路由已接入；所有者保护、空间锁及软删除沿用现有分层。
- 已提供 check_workspace_role_api.py、check_workspace_remove_api.py，导入检查通过；未收到明确数据库测试结果，不将其记为已通过。
- 用户已编写前端成员类型及查询、修改、移除 API。Vue 新增 WorkspaceMembersDialog，产品工具栏提供成员管理入口；管理员仅能移除普通成员，所有者可调整非所有者角色与移除成员。
- 角色修改和移除在弹窗内二次确认；保存时禁止关闭和路由跳转，操作后重新获取成员权限，错误保留在弹窗内。
- 前端构建、模拟接口浏览器验证通过：角色按钮权限、确认/取消、CSRF、保存中关闭限制、成功与失败后的列表刷新、普通成员拒绝访问、窄屏布局与控制台检查。真实后端联调和多连接并发仍待验证。


### P3 收尾验收进展（2026-11-27）

- 用户在角色修改、成员移除、接受邀请 API 三项运行指引后回复“可以了，继续”，按用户反馈记录这三项通过；本轮未由助手重跑数据库测试。
- 新增 tests/check_invitation_concurrency.py：两条独立 PostgreSQL 连接在空间锁之前同步竞争，覆盖同一邀请一次性消费、不同角色邀请竞争同一成员关系、失败请求不覆盖已生效角色和测试数据清理。
- 并发脚本导入检查通过，实际运行待用户验证；脚本需要临时提交随机测试记录并按本轮 UUID 清理，不发送邮件、不修改业务实现。
- 真实双账号邮件邀请闭环、受影响的 P1/P2 回归仍待验收，P3 暂不标记完成。


### P3 最终回归准备（2026-11-27）

- 用户在并发测试及真实双账号联调指引后回复“可以继续”，按用户反馈记录通过；未提供逐项日志或截图，助手未独立复验真实邮件闭环。
- 已适配旧产品验收、密码登录、密码重置测试：添加独立测试空间/所有者成员，改用带空间编号的产品地址，保留原有成功、退出和重置后失效断言。
- 认证整理、滑块、密码登录/重置与产品验收脚本的 Cookie 名改为读取配置。五个脚本导入检查通过，数据库/Redis 回归待用户运行。
- 尚未宣告 P3 最终验收完成，未提交本轮 Git 改动。


## P4 文档处理：下一阶段顺序

原方案目标保持不变：知识库与文档归属清晰，上传 → 任务处理 → TXT/Markdown 或 MinerU PDF 解析 → 预览；后续发布与索引就绪条件衔接 P5，不能将仅解析成功误标为已成功索引。

1. 先确定知识库、文档、版本、任务的字段与状态关系，再逐个模型手写和迁移；所有查询沿用 workspace_id 隔离。
2. 知识库创建/列表及权限，管理员写、普通成员只读可见资料。
3. 文件上传与受控存储：类型/大小校验、随机存储名、内容哈希，不公开服务器路径。
4. jobs 与 Worker：任务可查询、失败可见，再接 TXT/Markdown 读取。
5. MinerU PDF 适配：接入时核验官方接口与本机资源，用真实小样本验证页码和结构化结果。
6. Vue 上传、任务进度、解析预览由助手实现；业务核心继续由用户手写，测试由助手提供、用户运行。

上述为阶段顺序；最新完成情况见下方进度记录。


### P4 模型与目录约定（2026-11-28）

- 用户要求 RAG 与 Agent 分目录：最新位置为 backend/app/modules/rag/ 与 backend/app/modules/agent/；前者提供解析、索引和检索，后者按需调用前者并执行工具编排。
- 当前只创建知识库模型，继续沿用 models/schemas/repositories/services 分层，不将上传和数据库模型混入 rag。
- KnowledgeBase 模型已保存：workspace_id 外键、名称、visibility（workspace/managers，默认 managers）、创建/更新时间。模型存在不代表业务可见性校验已完成。
- 本轮检查时 Alembic 尚未导入新模型，知识库迁移待生成与检查。
- 发现用户创建了 backend/rag/__init__.py；与约定的 backend/app/rag/ 不一致，已在教学步骤中指出，未自动搬动用户文件。


### 知识库基础闭环（2026-11-28）

- 用户已实现知识库模型、Schema、Repository、Service 与 GET/POST 路由，迁移文件为 c5457420ed57；用户明确反馈知识库 API 测试通过。
- 用户保存前端 knowledgeBase 类型和 knowledgeBases API。助手新增 KnowledgeBasesView、KnowledgeBaseCreateDialog，接入导航和 /w/:workspaceId/knowledge；/knowledge 自动选择首个可访问空间。
- 后端过滤可见范围；创建按钮按当前成员权限显示，提交仍由后端鉴权。创建采用弹窗，默认仅管理员可见，保存中禁止关闭、跳转和退出。切换空间使用请求序号避免旧响应覆盖。
- 前端构建及模拟接口浏览器验证通过：创建、CSRF、权限拒绝、空间切换旧请求、刷新/后退、普通成员、无效空间。桌面表格、手机卡片布局。真实前后端联调待用户操作。
- 文档上传、文档版本、任务和解析仍待实现，本轮未提交 Git。


### 辅助模块归类（2026-11-28）

按用户确认，将 security.py、mailer.py、human_challenge.py 从 app/core 移至 app/utils，与 paths.py 同级。core 保留配置和连接；业务权限、事务继续由 services 承担。应用、测试（含 mock 路径）、脚本和结构文档的引用已同步，未保留旧路径兼容模块。

验证：密码基础测试、97 个应用/测试模块导入、模拟邮件成功/失败、拼图生成检查通过；导入部分旧测试触发了其模块级 Redis 摘要检查并通过。未发送真实邮件，未重跑数据库全套验收。本次未提交 Git。


### P4 上传闭环进度（2026-11-28）

- 文档与版本模型、上传 Schema、仓储、业务和 POST API 已保存。上传采用随机存储名、真实字节数和 SHA-256，支持 UTF-8 TXT/Markdown 与 PDF 入站校验。
- 管理员上传；知识库、关联产品均限定当前空间。复用登录与 CSRF 检查，上传异常已映射 HTTP 响应。
- 用户明确反馈 check_document_upload_service 和 check_document_upload_api 测试通过；助手未代跑真实数据库接口测试。
- 提交前写入失败会补偿删除本次原文件；最终提交结果不确定时保留文件，后续对账清理尚未实现。
- 下一步补文档分页列表及可见范围检查，再接上传 Vue；jobs、Worker、MinerU、解析预览仍未实现。
- 前端已提取 useProducts，构建和模拟接口逻辑检查通过；本轮未提交 Git。


### P4 文档列表与上传界面（2026-11-28）

- 用户反馈文档列表 API 测试通过：分页、知识库可见范围、空间隔离、删除过滤、角色变更。
- 用户保存文档 types/API；助手新增 DocumentsView 和 DocumentUploadDialog，知识库名称进入文档列表，路由沿用空间布局。管理员可弹窗上传并选关联产品；普通成员仅查看可见资料。
- 列表仅展示后端已有的名称、大小、时间；未推断解析状态。上传中阻止关闭与路由跳转，成功刷新第一页，失败保留表单。
- 前端类型检查和构建通过；模拟接口浏览器验证通过：导航、分页、multipart/CSRF、上传后刷新、忙碌时 Escape、扩展名拒绝、413、普通成员、移动端无横向溢出和控制台检查。真实上传联调仍待用户验证。
- 后续：jobs 与 Worker、TXT/Markdown 读取、MinerU 对接及解析预览。未提交 Git。


### 按业务模块整理（2026-11-28）

- 按用户要求迁移到 app/modules/{auth,workspaces,products,knowledge}，各模块内部保留 api/models/schemas/repositories/services。工作空间包含成员和邀请，知识库包含文档与版本。rag 和 agent 独立保留。
- 同步应用、测试、mock 路径及 Alembic 模型导入；公共异常、工具、基础设施仍留在模块外。
- 迁移前后 OpenAPI、数据库列和外键快照一致；101 个应用模块、301 处测试应用导入检查通过，80 项文件校验与存储测试通过；Alembic 离线 SQL 生成通过。未代跑真实数据库业务回归，未执行数据库变更。
- 刷新 SVG 已更换，前端构建通过；未提交 Git。后续教学以模块新路径为准。
