# ProductDesk 企业工程审查报告

> 整改跟踪（2026-12-03）：用户授权后，R01/R02/R03 已完成首批代码修复与专项回归（46 passed、1 deselected）。详见 [首批整改记录](p1-remediation.md)。下文保留审查时的发现；其余问题及生产验收未完成。

日期：2026-12-03（北京时间）。对象：当前工作区，包含尚未提交的 P9 改动。性质：代码与设计审查，不是生产安全认证；本轮没有改业务代码、迁移数据库、重启既有服务、提交或推送。

> 第2批：R04/R08/R09/R10 已改并通过专项回归；R15 门禁接线、R16 工单契约和 R20 类型归属已实施。浏览器/真实数据库与远端 CI 未验收，见 [工单整改记录](p2-ticket-remediation.md)。

> 第3批：R07/R11/R12代码已实施，稳定游标、最小身份字段及401/503恢复已做离线与模拟页面验证；真实链路待验。见 [第3批记录](p3-activity-identity-auth.md)。其余发现未全部关闭。

## 结论与范围

项目已有权限检查、CSRF、版本冲突、草稿幂等、短事务、任务补投、证据摘录和恢复演练，不能说成“没有工程规范”。主要问题是：不同入口的治理不一致；前端状态与接口返回语义没有完全闭环；目录、测试发现和文档随着阶段迭代留下了维护成本。适合继续完善为企业内部试点，当前证据不足以承诺生产规模化运营。

本报告列出 **22 项代码/工程发现（3 项 P1、12 项 P2、7 项 P3）**，另外列出 8 项上线能力缺口。P1 优先于新增功能，P2 在下一批工程整改处理，P3 随相邻功能渐进整理。代码推演与实际运行证据分别标注，不把静态发现描述为已发生的线上事故。

范围覆盖前端页面与公共组件、认证、租户权限、文档上传、RAG/Agent、工单、数据库事务、测试/CI、目录依赖、部署与运维。未逐行审计全部脚本，未进行真实攻击、生产压测、外部依赖漏洞数据库扫描或公网验收。位置行号对应审查时工作区。

## 一、优先修复的后端问题

### R01｜P1｜上传大小控制发生在表单解析之后

位置：`backend/app/modules/knowledge/api/documents.py:22`；`backend/app/integrations/storage.py:29`；`deploy/app/Caddyfile`。

证据：上传以 UploadFile 声明，鉴权是依赖，大小检查在业务文件校验/保存层。已安装 FastAPI `routing.py:468` 先 `await request.form(...)`，在 528 行才解析依赖；Starlette `formparsers.py:171` 的 max_part_size 只检查非文件字段，文件进入临时文件写入队列，1MiB 是落盘阈值而非文件总上限。当前 Caddy 未设置请求体大小上限。

影响：即使最终返回未登录或超限，服务器仍可能先接收并缓存大文件；未授权请求也可消耗临时磁盘、带宽和并发槽。这里没有声称能够越权保存业务文档。

建议：网关设置总请求体限制；应用接收层按实际收到的字节限额，不能只信 Content-Length；限制 multipart 文件数量；在可行的入口提前完成会话检查。业务层大小/格式校验仍保留。

验收：无会话、大文件、多个文件、无 Content-Length 的上传都应有界拒绝；临时文件清理可核验。动态 HTTP 复现本轮被运行环境阻塞，结论来自实际路由与安装框架调用顺序。

### R02｜P1｜流式回答先发正文，再复核权限与资料版本

位置：`backend/app/modules/conversations/streaming.py:146,182`；`backend/app/modules/knowledge/api/knowledge_bases.py:133,137`。

触发：检索成功后，等待模型期间管理员撤权或资料失效。代码先 yield delta，之后 check_answer_sources；失败时清空数据库待保存正文，却无法撤回已经发送给浏览器的内容。来源事件也携带正文，需同时明确发送时的权限策略。

注意：原文摘录校验已经存在，本问题是“发送时授权/版本校验时序”，不是声称 P9 又输出未经摘录校验的模型 token。

建议：当前知识回答已经缓冲到生成结束，可在发出最终正文前重新校验权限与来源；来源事件采用必要的最小字段或在发送前核验；Agent 知识输出沿用同一出口规则。明确撤权生效边界，不承诺撤回过去已授权发送的数据。

验收：检索后、首次正文前撤权/切换生效版本，客户端不得收到新的正文 delta。现有 `scripts/check_conversation_stream.py:test_revoked_access_discards_answer` 只断言最终保存为空，未断言网络事件没有正文，是测试盲区。

### R03｜P1｜旧问答入口绕开会话预算和模型用量记录

位置：`backend/app/modules/knowledge/api/knowledge_bases.py:76,100`；`backend/app/modules/knowledge/services/retrieval.py:206`；`backend/app/modules/rag/answer.py:151`；对照 `backend/app/modules/conversations/streaming.py:118`。

`/ask` 直接 generate_answer，`/ask/stream` 直接 stream_answer，未注入 CallBudget/ModelUsageRecorder，也没有会话消息保存。它们仍注册为可访问接口，不能因为当前页面没用就认为已下线。

影响：有合法知识库权限的用户可从另一入口发起真实模型调用，不受会话费用预算约束且不会进入同一用量统计。身份和知识库权限检查仍然存在，这不是匿名越权。

建议：核对外部消费者后正式退役未用接口，或让所有模型入口共用调用治理和用量采集；不能只删除前端函数。

验收：同一预算条件覆盖每个对外模型入口；达到预算后外部调用次数为零；保留接口的成功、失败、停止、未知 token 均可统计。

### R04｜P2｜工单“没有变化”仍增加版本并写操作记录

位置：`backend/app/modules/tickets/services/management.py:107,116`；`frontend/src/views/TicketsView.vue:143`。

前端始终提交当前 status，管理员还提交 assigned_to。后端以字段是否存在判断“有修改”，没有比较前后值；未改表单点击保存即可生成新的版本/活动，制造审计噪声和不必要的并发冲突。

建议：按规范化后字段的实际差异判断；相同值且无备注时拒绝或明确返回未变化。前端脏状态辅助禁用，后端仍独立判断。

验收：相同状态/负责人/标题重复提交不增加版本或记录；新增说明和真实修改正常提交。

### R05｜P2｜首次模型配置保存存在并发插入窗口

位置：`backend/app/modules/platform/model_config.py:185,188,199`；`backend/app/modules/platform/repository.py:get_model_configuration`。

前提：部署中存在两个不同的平台管理员；若当前只允许唯一管理员，该分支不触发，不应描述为当前必现故障。两个不同平台管理员同时首次保存：各自锁不同用户行，配置 id=1 尚不存在，FOR UPDATE 无行可锁，均可通过 expected_version=0 后尝试插入。唯一主键能避免重复行，但其中一次会成为未转换的数据库冲突，而非友好的版本冲突响应。此项为代码并发推演，未运行双事务复现。

建议：通过迁移预建单例，或采用插入冲突处理并重新执行版本校验；不要仅依靠捕获所有数据库异常。

验收：两管理员并发首次保存，只成功一次，另一次返回约定冲突；无 500、无覆盖。

### R06｜P2｜检索每次载入全部有效父片段编号

位置：`backend/app/modules/knowledge/services/retrieval.py:98`；`backend/app/modules/knowledge/repositories/document.py:list_active_parent_ids`；`backend/app/modules/rag/vector_store.py:91`。

SQL 获取全量 parent IDs 后拼接向量查询的 IN 表达式，成本随整个知识库增长，不随 top_k 保持有界。当前小资料集合理，不代表大库也合适；没有实测数值可宣称性能已超标。

建议：保留租户与有效版本约束，通过有界候选召回、SQL 再校验和孤儿索引治理减少全量枚举；需要评测时考虑版本清单的缓存/代际信息。不要为了性能删除权限过滤。

验收：在不同父片段规模下记录 SQL 行数、表达式字节数、内存、检索延迟和召回正确性，再选方案；不预设必须迁移向量库。

### R07｜P2｜工单处理记录无分页

整改状态：第3批代码已实施，离线及模拟页面验证通过；真实数据库/会话链路待验，见 p3-activity-identity-auth.md。以下为原发现。

位置：`backend/app/modules/tickets/services/management.py:48`；`frontend/src/views/TicketsView.vue:323`。

详情一次 `.all()` 读取全部活动，前端一次渲染全部。长期工单会持续增加响应体与 DOM 数量。

建议：按 created_at+id 稳定游标分批获取活动；详情与活动返回职责明确。验收包含相同时间戳、并发新增、翻页无重无漏及长文本。

## 二、前端交互与状态问题

### R08｜P2｜工单失败或换空间时仍展示旧列表

位置：`frontend/src/views/TicketsView.vue:51,100,173`。

load 失败只设置 error，不清 rows/total；切换空间仅清详情、页码和成员，不清列表。若新空间初始化失败或刷新收到 401/403/404，旧工单仍可能显示在新上下文/错误提示下面。详情失败也保留旧对象。

建议：区分同空间短暂刷新失败与权限/范围失效；后者立即清理受限数据和操作入口，跨空间加载不能显示上一空间列表。保留请求序号保护，并增加明确的 forbidden/unavailable 状态。

验收：A→B 且 B 失败、同空间撤权、详情被删除均不显示旧敏感对象。此项已完成代码推演，浏览器专项因环境限制未完成，不宣称截图验收通过。

### R09｜P2｜重命名工单后处理记录被空列表覆盖

位置：`frontend/src/views/TicketsView.vue:132`；`backend/app/modules/tickets/services/management.py:update_ticket`；`backend/app/modules/tickets/schemas.py:TicketDetail`。

renameSubject 把 updateTicket 返回值直接赋给 detail；更新接口仅 model_validate(record)，不加载活动，TicketDetail.activities 默认 []。已有处理记录因而暂时消失，刷新详情才能重新获取。记录未从数据库删除。

建议：明确 UpdateResponse 与 DetailResponse 契约；更新后读取完整详情，或合并已知字段并单独刷新活动。避免用不完整响应覆盖完整状态。

验收：已有多条活动的工单重命名，原记录仍可见且新改名记录可加载。

### R10｜P2｜未保存处理说明可被无提示丢弃

位置：`frontend/src/views/TicketsView.vue:100,127,190`。

只有 saving 防导航，没有 dirty 状态。填写说明后返回列表、切换页面或点刷新，均可丢失输入；open 成功后直接清空 note。

建议：对真实编辑建立脏状态；放弃编辑使用公共确认弹窗或保留本地内存草稿。只在有修改时提示，不能恢复冗余页面说明。

验收：返回、刷新、路由切换均保留或明确确认丢弃；保存成功后不再误提示。

### R11｜P2｜工单协作界面无法识别实际处理人

整改状态：第3批代码已实施，离线及模拟页面验证通过；真实数据库/会话链路待验，见 p3-activity-identity-auth.md。以下为原发现。

位置：`frontend/src/views/TicketsView.vue:80,301,323`；`frontend/src/api/tickets.ts:ManagedTicket`。

成员列表仅管理员加载，普通成员看到“已分配”而不是负责人名称；活动已有 actor_id，但 UI 仅展示状态、时间和说明，未展示操作者。难以完成“谁处理、联系谁”的售后任务。

建议：后端在工单权限范围内返回安全显示身份，不为展示姓名开放完整成员目录；处理停用/退出人员的历史显示策略。

验收：管理员、负责人、创建人各自可见范围正确；活动可追溯人员，且未获权限的成员目录仍不能读取。

### R12｜P2｜会话过期后的页面恢复不完整

整改状态：第3批代码已实施，离线及模拟页面验证通过；真实数据库/会话链路待验，见 p3-activity-identity-auth.md。以下为原发现。

位置：`frontend/src/api/http.ts`；`frontend/src/router/index.ts:22`；`frontend/src/utils/loginRedirect.ts`。

路由进入时检查登录，但停留页面中的业务 401 没有统一恢复协调；重新登录 redirect 仅允许邀请路径，工单详情/查询参数不能保留。503 也跳到登录页，认证依赖故障和需要登录混在导航结果中。

建议：统一处理明确的业务 401，去重提示并保留安全的站内目标路由及必要 query；503 保留失败重试状态。登录失败本身不应触发循环重定向。保留敏感输入必须以安全、短生命周期为前提。

验收：停留页会话失效后可重登返回工单；认证服务短时不可用不假装密码错误；禁止外部 URL、协议相对路径和循环跳转。

### R13｜P3｜AppSelect 选项动态变化时活动索引未同步

位置：`frontend/src/components/common/AppSelect.vue:110`。

只监听 disabled；菜单打开期间 options 缩短/清空或外部 modelValue 变化，active 可能越界，aria-activedescendant 指向不存在节点，Enter 无操作。

建议：监听 options/选值变化，重定位活动项，空列表关闭；键盘行为仍走唯一公共组件。

验收：菜单打开后替换、删减、清空选项，键盘与读屏状态有效。

### R14｜P3｜公共组件仍有独立色值与图标

位置：`frontend/src/components/common/AppSelect.vue:159,219`；`frontend/src/components/common/ResourceActions.vue`；`frontend/src/styles/base.css`。

AppSelect 手写 SVG 勾选；下拉/操作菜单写死白色、边框、阴影、悬浮色，和公共 token 并存。不是所有局部 CSS 都应删除，但这些基础视觉违反当前单一图标/样式入口的约定。

建议：使用 AppIcon 与公共语义变量，保留局部布局；不能顺便推翻当前浅色紧凑设计。验收桌面/手机、聚焦/禁用/错误与键盘交互。

## 三、契约、测试与目录组织

### R15｜P2｜UUID 回归未接入 CI 质量门禁

位置：`frontend/tests/requestId.test.mjs`；`frontend/package.json:6`；`backend/scripts/check_code_quality.py`；`.github/workflows/ci.yml`。

新 UUID 测试存在且本轮手动 3/3 通过，但 package.json 无 test 命令，质量入口/CI 也没有执行 Node tests。后续退回只用 randomUUID 时仍可能通过门禁。

建议：加入标准测试命令并接到 CI；源码格式检查之外覆盖测试文件。验收通过故意破坏备用分支确认 CI 真正会失败，再恢复。

### R16｜P2｜部分 API 缺少明确响应契约

位置：`backend/app/modules/tickets/api.py:14`；其他管理端点逐项盘点。

工单分页端点没有 response_model 或返回类型，OpenAPI 无法明确 items/total；前端却手写具体 ManagedTicket 数组。编译成功不能验证实际 HTTP 返回结构。

建议：补分页 Schema、对齐更新/详情语义；对主要端点做 OpenAPI 差异/契约检查。先解决实际接口，不必立刻引入全套 SDK 生成平台。

验收：分页、空态、错误码、空值与活动字段有可机器检查的约定；不靠 as 强制转换掩盖字段缺失。

### R17｜P3｜scripts 同时承担四种职责，pytest 发现依赖长白名单

位置：`backend/scripts/`（本轮本地 170 文件）；`backend/pyproject.toml:46`。

同目录混合 check_* 单元测试、真实服务演练、浏览器验收、导入维护工具、评测。pytest testpaths 显式列举大量脚本，新增文件容易漏跑。不能把全部 scripts 自动收集，否则可能误执行真实外部操作。

建议：纯测试迁入 tests/unit、tests/integration、tests/ui；scripts 保留显式运维 CLI；评测入口先保留并建立索引。迁移前后比较 collected nodeids，保留 --integration/--live 门槛。

### R18｜P3｜基础设施层反向依赖业务异常

位置：`backend/app/integrations/storage.py:12`。

底层存储直接导入 knowledge 的 UploadTooLargeError/UploadValidationError，使存储适配器绑定知识库业务。未来头像或其他附件复用容易带入错误依赖。

建议：基础文件错误归 integrations/common，在业务边界映射为领域错误；只迁移真实共用能力，不新造通用框架。验证异常状态码、上传补偿不变。

### R19｜P3｜后端模块入口命名缺乏统一语义

位置：`backend/app/modules/tickets/api.py` 与 `router.py`，对照 auth/api/router.py、knowledge/api/、platform/router.py。

不同模块规模允许不同目录深度；具体问题是 tickets 的 api.py 代表正式工单、router.py 代表草稿，仅凭名称无法定位。不能以“所有模块必须同样深”为目标盲目拆分。

建议：tickets/api/management.py、drafts.py 由 router.py 汇总，或保留平面并使用明确文件名；以职责可发现性为验收标准。

### R20｜P3｜前端类型分散与旧 API 死入口

位置：`frontend/src/api/tickets.ts:28`；`frontend/src/types/`；`frontend/src/api/knowledgeBases.ts:32,50`。

工单实体定义在请求文件，其他实体放 types；旧 askKnowledgeBase/streamKnowledgeBaseAnswer 搜索仅命中定义，当前页面没有调用。业务入口与类型归属不一致，旧封装增加两个流式协议维护面。

建议：同一领域类型只有一个来源；API 文件专注请求契约。清理旧封装前核对消费者，后端退役按 R03 独立处理。

### R21｜P3｜少数页面承担过多状态职责

位置：`frontend/src/views/ConversationsView.vue`（720行）、`TicketsView.vue`（582行）、`ProductDetailView.vue`（461行）；含模板/CSS，行数不是缺陷阈值。

会话页同时处理空间、产品范围、历史筛选、缓存、导航与布局；工单页同时处理列表、详情、编辑与权限。R08/R09/R10 说明实际已有状态边界遗漏。

建议：按任务拆工单详情/处理表单和独立数据状态组合函数；共享有实际重复的请求过期保护。不要按行数拆出大量仅转发 props 的碎组件，也不强制引入全局状态库。

### R22｜P2｜“当前入口”与历史阶段记录相互矛盾

位置：`AGENTS.md`；`docs/frontend-development.md` 末尾；`docs/p8-learning-progress.md` 末尾；`docs/p9-closeout.md`；`docs/work/active/`。

P9 已有本地收尾记录，但 AGENTS 仍保留“P9仅维护规划”等旧状态，前端文档末尾还写 P8暂停；active 中有已收尾批次。虽然历史段落部分标注了被替代，恢复工作仍需人工比较多个入口，容易误操作旧阶段。

建议：建立一个很短的 CURRENT 状态入口，写当前阶段、代码基线、未提交改动、部署版本、阻塞与下一批；历史留日期和“已替代”标记，已结束批次归档。状态入口链接原始证据，不复制一套事实。

验收：新会话仅通过唯一入口即可区分本地完成、用户运行证据、未部署与待验收。

## 四、目录结构整改目标

现有 backend/frontend/deploy/docs 顶层分区可以保留；无需重建仓库或引入微服务。根目录 app、backend/backend 以及本地交接快照不应直接当作重复生产代码：本轮 git ls-files 未发现这些路径的受跟踪文件，不能据目录名推断有双份实现，更不应未经核对删除。

| 区域 | 建议职责 | 执行约束 |
|---|---|---|
| backend/app/api | 聚合路由、公共健康入口 | 不塞领域业务 |
| backend/app/modules/<domain> | 领域接口、Schema、Service、持久化 | 小模块可平面；有多个子域再分目录 |
| backend/app/integrations | 文件、邮件、外部供应商适配 | 不依赖具体领域的业务异常 |
| backend/app/jobs | 队列启动、调度和任务基础设施 | 业务状态规则仍在对应领域 |
| backend/tests/unit | 纯离线规则测试 | 禁止本地密钥和真实服务 |
| backend/tests/integration | SQL/Redis/HTTP 集成 | 隔离夹具，显式启用 |
| backend/tests/ui | 浏览器行为与视口验证 | 明确模拟/真实 API，稳定定位 |
| backend/scripts | 初始化、导入、备份恢复、诊断 CLI | --apply/--live 等副作用边界清晰 |
| backend/evals | 固定数据、指标、有限实验结果 | 区分开发/保留/独立人工标签 |
| frontend/src/views | 路由页面的组合 | 不继续扩张为所有状态集中地 |
| frontend/src/components | 公共控件与领域展示 | 基础控件只有一套外观 |
| frontend/src/composables | 可复用状态/生命周期 | 不写 DOM 样式或绕过权限 |
| frontend/src/api、types | HTTP 协议与共享领域类型 | 类型定义单一来源；契约可检查 |
| frontend/src/styles | base/forms/tables 公共规范 | 保持用户已有约束 |
| docs | 产品、架构、开发和运维稳定文档 | 单一当前状态入口 |
| docs/work/active、archive | 当前批次与历史证据 | 完成后归档，不复制业务源码 |

迁移顺序：先补关键行为回归→移动纯测试→统一工单路由/类型→小范围抽离状态→清理死入口→归档文档。一次只迁移一个职责边界，保留可复现命令；测试节点数变化必须解释。不要先大搬家再修 P1。

## 五、企业上线能力缺口（与代码 bug 分列）

| 编号 | 缺口与现有事实 | 最小可验收补齐方式 |
|---|---|---|
| G01 | 单轮预算不能限制同账号/同空间新建多个会话并发调用；没有持久空间总额度 | 先测实际服务容量，设置用户/空间有界并发及速率；达到限制明确429/503；如承诺费用额度则做原子预留/结算 |
| G02 | 工单目前是最小 open/processing/closed 流程，缺客户主体、优先级、到期、升级规则等企业业务定义 | 与目标售后岗位明确必需字段和处理责任；选择最小闭环，不一次开发完整 CRM |
| G03 | 原文匹配只证明片段归属，不证明资料真实性、语义相关性或上下文条件完整 | 建独立人工评测：适用型号、版本、否定条件、相邻段落、错误引用、合理拒答；保留失败集，建立业务可接受阈值 |
| G04 | 运维只有只读快照与本地日志，未形成持续告警响应 | 接企业已有调度/监控，覆盖Worker/Beat、Milvus、磁盘、队列、模型失败和费用；演练告警到责任人及恢复闭环 |
| G05 | 保留策略仅报告候选，无正式归档/永久删除闭环 | 先确定不同数据保留规则，提供 dry-run、影响预览、审批、删除审计和备份到期同步；不直接开启定时删除 |
| G06 | 备份与隔离恢复已有证据，但生产 RPO/RTO、排程、异地加密备份未验收 | 以完整客户关系/等待审批/原文件/全向量恢复做演练；记录从故障到恢复可用的总时长，不只记录SQL恢复 |
| G07 | 有 CI 配置不等于远端已执行/分支已强制；供应链和发布追踪不足 | 在授权仓库核实必需检查；增加依赖与密钥扫描，保存不可变镜像和提交/迁移/配置版本，验证回滚约束 |
| G08 | 当前单机 Compose；Dockerfile 信任所有转发来源、容器能力和请求边界需按真实网络加固 | API不直接对外；限制可信代理来源，确认日志真实IP；配置必要资源/磁盘限制和安全响应头。没有发现当前Caddy路径可直接伪造IP的证据，不把硬化项报成已证实攻击 |

不列为必做：微服务拆分、Kafka、多智能体、神经重排、向量库迁移、Kubernetes。只有容量、业务和维护收益证据支持时再引入。

## 六、验证记录与限制

- 已实际通过：Ruff 静态检查；463 个 Python 文件格式检查；Prettier src；vue-tsc；Vite 构建（264模块）；Node UUID 测试3项；摘录与费用同步专项18项（3.15秒），显式排除1项需要事件循环的 failed_stream 测试。
- 全量质量入口前4步通过，第5步 pytest 在120秒处超时。本轮不是“5/5通过”。uv 最初因 D:/AIData/Cache/uv 锁文件权限失败，改用已有 .venv 解释器运行同一脚本，没有改系统缓存权限。
- 随后的定点异步测试捕获到 Windows `socket.socketpair → accept → ProactorEventLoop` 初始化阻塞，尚未进入相关业务断言。不能据此说业务代码有死锁，也不能通过延长超时宣称解决。
- 上传和流式动态探针、浏览器专项均未完成，已停止本轮启动的测试会话；没有可用的本轮截图验收结论，没有连接真实模型/数据库，也没有重启用户应用。
- 后端 P1 依据业务调用链与安装版 FastAPI/Starlette 源码；并发问题明确是静态推演。前端问题通过赋值、默认字段、失败分支与模板交叉核对。
- 未更改任何既有业务代码。审查报告和阶段记录是本轮交付；运行探针位于忽略的 backend/test-artifacts/enterprise-review，仅用于后续补验。

## 七、整改批次与完成标准

1. **安全与调用治理**：R01/R02/R03。统一入口预算/用量、修复发送前权限复核、接收层上传限额。先补能失败的针对性测试，再改代码。
2. **售后真实操作闭环**：R04/R05/R07/R08/R09/R10/R11/R12。优先修数据状态与契约，再验桌面/手机、撤权、乱序、冲突、重复保存、未保存输入。
3. **工程组织与持续门禁**：R15/R16/R17/R18/R19/R20/R21/R22；R13/R14 随组件回归一起处理。保持权限与事务行为不变，确保迁移后测试仍被发现。
4. **试点到上线**：R06 与 G01—G08，按客户规模补证据。真实部署、外发告警和永久删除另按明确环境授权执行。

**必掌握**：格式通过不代表行为正确；数据库最终未保存不代表网络未泄露；单轮预算不等于所有接口或整个租户有额度；目录统一的目的在于职责清楚和可验证，不是机械增加文件夹。

本轮是审查交付，无建议手写代码。后续修复不应把本报告的静态发现自动标为“已修复/已验收”。



## 2026-12-03 后续整改状态

本报告保留发现时事实；当前逐项状态见[p4工程收尾](p4-engineering-closeout.md)及[CURRENT](../../../CURRENT.md)。R06规模验收和G01—G08各项企业条件尚未全部关闭，不将本地回归等同上线完成。
