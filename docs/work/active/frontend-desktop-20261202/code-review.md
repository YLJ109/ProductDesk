# 桌面前端清单补齐：代码审查

审查标识：frontend-desktop-20261202。用户授权直接修复和验证，移动端排除。

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

| 验证项 | 状态 | 证据 |
| --- | --- | --- |
| 类型、生产构建、规范 | 通过 | check_code_quality 12/12 |
| 浏览器回归 | 通过 | check_frontend_states_ui、check_management_ui、check_chat_navigation_ui、check_reference_layout_ui、check_approval_ui、check_product_support_ui |
| CI | 未运行 | 本地工作区未提交，无远程流水线 |

实现与本轮技术验收完成，用户视觉认可待反馈。审查记录的自动事实以下方探针区为准，不把测试全绿等同没有其他缺陷。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 0 | 4 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 3 | 0 |  |
| repo-guard | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 通过 | 0 | 0 | 1 | 0 |  |

### 问题详情

#### [medium] 状态筛选请求乱序会显示不属于当前筛选的工单

静态推演：同一空间先选择待处理，随后立即选择已关闭；第二次响应先完成、第一次响应后完成时，旧 rows/total 会覆盖已关闭列表，且旧 finally 会提前释放 loading。为每次列表请求增加序号，并在成功、失败和收尾三个分支校验请求身份。

- 问题 ID：behavior-review-1
- 位置：frontend/src/views/TicketsView.vue:46
- 状态：已处置（reconciled）
- 处理说明：TicketsView.load 现以 listRequest 请求序号、disposed 和 workspace 同时校验成功、异常及finally；旧筛选响应不再改变 rows、total 或 loading。

<details>
<summary>代码依据与验证记录（展开）</summary>

本次为用户明确指定的当前前端行为审计，不将存量问题归因给本轮作者。TicketsView.vue:41-55 的 load() 仅以 workspace scope===id.value 判断响应有效；:123-126 watch(filter) 每次改选都直接调用 load；:146-154 筛选器没有 loading 禁用。listTickets(workspaceId:string,page:number,status:string)（frontend/src/api/tickets.ts:55 起）按状态发送查询；backend/app/modules/tickets/services/management.py:list\_tickets 明确按状态过滤统计与列表。交错为 A(open)启动→B(closed)启动→B写closed→A仍满足同workspace校验并写open；没有请求取消或序号保护。仅静态取证，未运行测试。 复审：已重新读取修复后源码；主执行器报告新增浏览器模拟检查先复现旧筛选失败、修复后筛选/详情/邀请乱序场景通过。本探针未独立运行测试。

</details>

#### [medium] 后点击的工单详情会被先点击请求覆盖

静态推演：详情尚未返回时连续点击同一空间两行的查看详情，列表没有被加载态锁定。较早请求后完成时会将 detail、负责人和状态重置成较早工单，后续保存将针对这个被覆盖的工单。详情读取应按工单ID及请求序号隔离，离开详情时也要失效旧读取。

- 问题 ID：behavior-review-2
- 位置：frontend/src/views/TicketsView.vue:77
- 状态：已处置（reconciled）
- 处理说明：TicketsView.open 现以 detailRequest、disposed 和 workspace 同时校验；closeDetail 及卸载使旧详情请求失效，旧响应不再替换最后选择。

<details>
<summary>代码依据与验证记录（展开）</summary>

TicketsView.vue:73-85 open(item) 在 await readTicket(scope,item.id) 后仅校验 workspace，随后写 detail/note/assignee/nextStatus；:187 的查看详情按钮无详情 loading 或 busy 保护。A工单请求和B工单请求可同时启动，B先完成后A后完成，两者scope均相同，A覆盖B。:98-108 submit 使用 detail.value.id 及当前表单提交，因此实际处理目标跟随被旧请求替换的detail。readTicket(workspaceId:string,id:string) 在 frontend/src/api/tickets.ts 按传入id取详情；无请求合并协议。静态推演，无实际数据库写入或浏览器复现。 复审：已重新读取修复后源码；主执行器报告新增浏览器模拟检查先复现旧筛选失败、修复后筛选/详情/邀请乱序场景通过。本探针未独立运行测试。

</details>

#### [medium] 邀请翻页响应乱序会把旧页数据显示在新页码下

静态推演：邀请列表总数超过一页时连续向后翻页，分页按钮在读取期间仍可用；第三页先返回、第二页后返回后，页码保持第三页但表格显示第二页。读取失败也可能从旧空间写入当前 error。增加独立 loading 与请求序号，在结果、异常和收尾分支同时核验当前空间、tab和页码。

- 问题 ID：behavior-review-3
- 位置：frontend/src/views/WorkspaceManageView.vue:64
- 状态：已处置（reconciled）
- 处理说明：WorkspaceManageView.loadDetails 现以 detailsRequest、disposed 校验回调，成功还检查当前空间与tab；路由切换及卸载使旧请求失效，并新增读取加载提示。

<details>
<summary>代码依据与验证记录（展开）</summary>

WorkspaceManageView.vue:57-72 loadDetails 在请求前清空邀请，不设置读取busy/loading；:64 使用当时invitePage发送请求，:65 仅判断空间id，未判断页码/tab/请求身份。:217-227 TablePagination仅disabled=busy，而busy由写入或成员操作设置，翻页立即改invitePage并再次loadDetails。交错page2 A→page3 B→B写page3 items→A写page2 items，invitePage仍为3。:70-71 catch不核验id，跨空间旧失败可污染当前错误状态。共同根因是未隔离列表请求身份。仅静态检查，未执行测试。 复审：已重新读取修复后源码；主执行器报告新增浏览器模拟检查先复现旧筛选失败、修复后筛选/详情/邀请乱序场景通过。本探针未独立运行测试。

</details>

#### [medium] 删除工单后保留旧详情重试目标，列表失败重试会请求已删除工单

静态推演：open 设置 retryDetailId；删除成功后 removeTicket 仅将 detail 置空，没有清理该编号。随后列表请求失败时，新增 retryLoad 会优先请求已删除的详情而非重载列表，出现持续404。删除成功应调用 closeDetail 清理旧读取与重试目标，或明确区分列表/详情错误的恢复入口。

- 问题 ID：behavior-review-4
- 位置：frontend/src/views/TicketsView.vue:123
- 状态：已处置（reconciled）
- 处理说明：TicketsView.removeTicket 删除成功后调用 closeDetail 清除旧 detailRequest 与 retryDetailId；retryTarget 明确 initialize/list/detail，各失败分支记录自身恢复目标，retryLoad 按目标分派，列表503不再打开已删除详情。已重新读取当前源码静态确认。

<details>
<summary>代码依据与验证记录（展开）</summary>

新增恢复路径可达：TicketsView.vue:93 将 retryDetailId=item.id；:106-108 retryLoad 只要该值非空即 open；:120-124 removeTicket 删除成功后 detail=null 并 load，未调用 :110-114 closeDetail。当 delete 成功而 listTickets 返回503，重试 readTicket(deletedId) 返回404，仍保留相同 retryDetailId，无法通过该按钮恢复列表。backend/app/modules/tickets/services/management.py:\_query 排除 deleted\_at 非空记录，故删除后详情不可读。静态推演，已立即通知主执行器，未独立运行测试。 复审位置：TicketsView.vue:116-125 retryLoad/closeDetail，:132-136 removeTicket；:60-64 列表错误设list，:90-94 初始化错误设initialize，:109-113 详情错误设detail。新增 check\_frontend\_states\_ui.py 末尾含初始化失败后恢复空间与工单列表检查；主执行器仍负责执行该增补，本探针不宣称已独立运行。

</details>

#### [medium] 直接并发选择空间的测试缺口不构成本轮待补项

复核确认空间和知识库选择器在 loading 或 historyLoading 时禁用，正常桌面操作不能发起原建议的两次并发范围切换；因此撤销将该不可直接触达操作计为本轮必补场景。新测试另外验证了可触达的历史切换旧响应隔离。

- 问题 ID：test-coverage-1
- 位置：backend/scripts/check\_chat\_navigation\_ui.py:47
- 状态：误报（false-positive）

<details>
<summary>代码依据与验证记录（展开）</summary>

ConversationsView.vue:118-148 用 historyRequest 防止过期列表写回，196-211 用 scopeRequest 防止旧知识库写回；check\_chat\_navigation\_ui.py:47-48 直接生成知识库结果，78-117 顺序执行空间切换，没有交错响应。已核对 check\_conversation\_ui.py、check\_conversation\_history\_ui.py、check\_reference\_layout\_ui.py 和 check\_management\_ui.py，当前材料未包含该乱序场景。属于本轮清单尚需补齐的验证，不宣称已发现生产行为错误。；复核补证：ConversationsView.vue:325、338 的 :disabled="loading \|\| historyLoading" 限制选择器；loadBases:202 在请求前同步设置 loading，:205 的 scopeRequest 判断及 onBeforeUnmount 的序号失效仍保留。check\_frontend\_states\_ui.py:203-226 控制旧 c2 消息请求延迟，切回 c1 后释放旧响应并断言旧正文不出现。不据此宣称所有程序式范围改变均经动态验证。

</details>

#### [medium] 失败页面保留入口尚未验证重试恢复

当前历史加载错误断言止于展示告警和保留 URL；没有将接口恢复后点击重试。管理列表也主要覆盖成功和删除后空态。因此错误入口即使无效、恢复后仍残留错误或输入一直禁用，当前检查仍可通过。建议至少增加历史 503→重试成功和一个管理列表 503→重试成功，检查错误消失、正文/列表恢复及操作可用。

- 问题 ID：test-coverage-2
- 位置：backend/scripts/check\_reference\_layout\_ui.py:233
- 状态：已处置（reconciled）
- 处理说明：check\_reference\_layout\_ui.py:235-238 恢复 unavailable 接口后点击重试，断言 message-error 消失及 message-bubble 恢复；check\_frontend\_states\_ui.py:147-153 将工单列表503恢复成功并通过真实重试按钮重新显示列表，覆盖管理列表恢复。主执行器报告两脚本实际通过，本探针仅静态复核新增断言，未自行运行。

<details>
<summary>代码依据与验证记录（展开）</summary>

check\_reference\_layout\_ui.py:100-103 对 unavailable 固定返回503；233-235 只断言 message-error 和 URL，随后直接跳往 older。ChatPanel.vue:431-432 重试调用 loadHistory(true)，disabled 状态依赖 historyError（94）；KnowledgeBasesView.vue:143-147 与 DocumentsView.vue:128-132 提供失败重试/加载态。check\_management\_ui.py 的相关业务 API fixtures 未模拟这些加载失败。

</details>

#### [medium] 公共弹窗缺少忙态关闭与焦点恢复断言

公共控件专项验收目前测了初始输入聚焦和 Escape 关闭，未测请求待处理时 Escape/关闭不会提前退出，以及关闭后恢复打开入口焦点。遗漏 busy 保护或 previousFocus 恢复时现有断言无法发现。建议延迟一次保存响应，验证忙态关闭被阻止、完成后可关闭且焦点回到原触发按钮。

- 问题 ID：test-coverage-3
- 位置：backend/scripts/check\_management\_ui.py:528
- 状态：已处置（reconciled）
- 处理说明：check\_frontend\_states\_ui.py:185-201 延迟重命名 PATCH，断言 aria-busy=true、Escape 后仍可见且关闭按钮禁用；释放409响应后检查错误文案，再 Escape 关闭并断言焦点回到 trigger。主执行器报告脚本实际通过，本探针仅静态复核。

<details>
<summary>代码依据与验证记录（展开）</summary>

AppDialog.vue:17-25 保存 previousFocus 并在关闭时 focus，28 用 busy 阻止 close，52 禁用关闭按钮。check\_management\_ui.py:528-534 只检查重命名输入聚焦和 Escape 后 dialog 不存在；337-350 检查成员弹窗尺寸/取消/Escape，无 pending 请求或恢复焦点断言。已检索相关 check\_\*ui.py，无替代断言。

</details>

#### [medium] 初始化失败的重试未恢复权限上下文

当 initialize 的工作空间、当前用户或成员请求失败时，新增重试入口只调用列表 load；即使网络恢复也不重新取得 spaces/userId/members，因此选择器或处理权限信息仍不完整。建议未完成初始化时重试 initialize，初始化完成后再区分详情和列表重试。

- 问题 ID：impact-analysis-1
- 位置：frontend/src/views/TicketsView.vue:106
- 状态：已处置（reconciled）
- 处理说明：TicketsView.vue:46,62,92,111,116-121 增加明确 retryTarget，初始化/列表/详情各自失败时记录入口；初始化失败重试重新获取空间、当前用户、成员和列表。删除成功调用 closeDetail 失效旧详情请求。check\_frontend\_states\_ui.py 末尾新增 /workspaces 失败后重试恢复空间选择和工单列表的断言。静态复审确认覆盖原可达路径；浏览器执行结果由主执行器记录。

<details>
<summary>代码依据与验证记录（展开）</summary>

initialize():Promise&lt;void&gt; 在 TicketsView.vue:65-85 读取 listWorkspaces/getCurrentUser/listWorkspaceMembers；失败落入共享 error。retryLoad():void 在 :106-109 仅 open 或 load，无法恢复初始化。新增状态脚本目前仅模拟 /tickets 503，不覆盖 /workspaces 初始化失败。

</details>


reconciliation：total=0 / done=0 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

- 模式：worktree；base=65ed92d772d0d49263c294baf80a54c0c2077ee6；目标为当前工作区。
- 自动快照记录仓库暂存/未暂存及未跟踪文件；实际探针范围限定桌面前端，不能解读为全仓已审。现有大量历史业务代码不归因本轮。
- 本轮差异：backend/test-artifacts/frontend-completion/scope.json、changes.diff；修改前快照同目录 before。未跟踪的 Vue 文件已直接读取当前完整内容。
- 行为范围：会话/范围切换、历史请求、SSE 取消、审批、工单列表/详情、邀请翻页和失败恢复。
- 规范范围：公共控件样式所有权、管理列表与公共组件、CSRF/权限/版本调用边界。规则包与执行证据见各 JSON。
- 影响范围：前端 API 调用方、公共样式传播、错误恢复目标，未修改后端业务契约。
- 三个独立代理承担四探针，主执行器负责修复和浏览器测试，修复后探针重新只读复审；未把代理静态判断说成其自行运行测试。
- 无真实模型/数据库/部署验收；auth 视觉与富文本内部样式未改；无新增移动适配。不证明完整无障碍认证。

## 4. 测试与验收

| 覆盖率指标 | 目标 | 状态 | 实测结果 |
| --- | --- | --- | --- |
| 增量行覆盖率 | 85% | 未测量 | 未提供覆盖率报告 |
| 分支覆盖率 | 80% | 未测量 | 未提供覆盖率报告 |

测试质量探针已复核旧证据和新增故障注入用例，不编造覆盖率。六组浏览器为真实 Vue 与模拟接口。新增测试先复现旧工单筛选覆盖错误，随后同一用例在修复后通过。最后增补停止恢复和删除后重试用例，单独 Ruff 与状态脚本复验；并非重复全套构建。

用户五项验收：美观与桌面截图、公共样式统一、模块职责检查、代码审查问题处置、状态完整性矩阵均有本轮证据；详见 docs/frontend-completion-checklist.md。手机体验按用户明确要求排除。视觉审美仍由用户确认，不以此报告代替。
