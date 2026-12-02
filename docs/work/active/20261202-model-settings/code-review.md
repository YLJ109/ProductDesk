# 代码审查 · 网页模型配置、环境边界与提示词目录

审查标识：20261202-model-settings

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

测试：规范检查12/12、模型配置离线/真实隔离数据库/真实浏览器、配置加载、提示词模板、连接生命周期及历史改写回归通过。CI 未运行，无提交或合并操作。审查发现的问题及修复状态以探针记录为准，不由测试通过替代静态判断。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 2 | 0 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| repo-guard | 是 | 通过 | 165 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 跳过 | 0 | 0 | 0 | 0 | 本轮已由行为探针追踪模型工厂、公开Agent、对话与RAG调用方；未额外运行独立影响分析探针。 |

### 问题详情

#### [high] 全局异步连接池被跨事件循环复用

静态推演：保存网页模型配置后，连续调用公开 /agent/ask，或与 SSE 请求交错，会让共享 AsyncClient 中的 keep-alive 连接跨已关闭或不同事件循环使用，可能使后续请求异常。应按执行循环/请求生命周期管理异步池，或将普通接口调度到统一应用循环。

- 问题 ID：behavior-review-1
- 位置：backend/app/modules/rag/answer.py:70
- 状态：已处置（reconciled）
- 处理说明：复核 answer.py:74-91、94-109、112-135：全局缓存已移除；客户端按 model\_runtime\_scope 创建和登记，退出时屏蔽取消、同步关闭并等待异步关闭。stream\_agent:179、stream\_answer:157、rewrite\_question:177、generate\_answer:141 覆盖现有生产执行入口，因此连续 asyncio.run 不再共用连接池。新增 check\_model\_runtime\_scope.py:62-77 使用真实本机 HTTP、连续两个循环并断言全部客户端关闭；实际运行通过由主执行器报告，本探针只读核对测试源码。

<details>
<summary>代码依据与验证记录（展开）</summary>

新增 model\_http\_clients() -&gt; tuple\[httpx.Client, httpx.AsyncClient\] 在 answer.py:70-75 使用 lru\_cache(maxsize=1)，create\_chat\_model():87-105 将同一个异步客户端交给每个数据库配置模型。现有公开 ask\_agent(workspace\_id: UUID, knowledge\_base\_id: UUID, data: AgentRequest, session: SessionDep, current\_user: CurrentUserDep, response: Response) -&gt; AgentResponse，agent/router.py:31-48 调用 run\_agent(question: str, \*, workspace\_id: UUID, user\_id: UUID, knowledge\_base\_id: UUID) -&gt; AgentResponse；service.py:104 每次 asyncio.run(collect()) 新建并关闭循环。httpcore/\_async/http11.py:54、217、254-258 保留并复用 network\_stream；httpcore/\_backends/anyio.py:115 使用 anyio.connect\_tcp，实际 anyio/\_backends/\_asyncio.py:2939 用当前循环 create\_connection 创建 transport。交错：请求 A 在循环 A 建立并归还连接，asyncio.run 关闭 A；请求 B 的循环 B 取得全局缓存池，在池内连接读写或关闭时使用循环 A 的 transport。新代码把原每模型生命周期扩为全进程生命周期，触发已有多循环入口的边界错误。未运行复现；源码实现链路已核对。

</details>

#### [high] 公开 Agent 入口没有固定单轮模型快照

静态推演：/agent/ask 与 /agent/ask/stream 不经过主对话快照层；管理员在路由判定后保存模型配置，业务节点会在同一轮改用另一连接，违反修改仅影响下一轮的契约。应在 stream\_agent 未继承快照时加载并设置快照，并在正常、异常和取消收尾时恢复。

- 问题 ID：behavior-review-2
- 位置：backend/app/modules/agent/service.py:180
- 状态：已处置（reconciled）
- 处理说明：复核 service.py:179 已在公开 Agent 共用 stream\_agent 最外层进入作用域。answer.py:114-116 首次创建模型后在当前上下文固定 RuntimeModel，后续 graph 路由和业务节点经 load\_runtime\_model 复用快照；作用域 answer.py:82、86 恢复原上下文，保留主对话已固定的外层模型，正常、异常、生成器关闭均走 finally。check\_model\_runtime\_scope.py:63-71 在同一轮两次创建模型之间切换 fixture 配置仍保持首轮模型，下一轮采用新模型；主执行器报告实际通过，本探针只读核验。

<details>
<summary>代码依据与验证记录（展开）</summary>

设计契约 docs/model-configuration-development.md:17：知识问答与综合助手每轮取得同一运行时快照，修改只影响下一轮。实际 async def stream\_agent(question: str, \*, workspace\_id: UUID, user\_id: UUID, knowledge\_base\_id: UUID, history: list\[tuple\[str,str\]\] \| None = None, product\_id: UUID \| None = None, execution\_callback: BaseCallbackHandler \| None = None, usage\_callback: BaseCallbackHandler \| None = None) -&gt; AsyncIterator\[tuple\[str,dict \| list\[dict\]\]\] 位于 service.py:168-210，仅设置截止时间，无 current\_model 固定。agent/router.py:46-48 普通入口和 :79 流入口直接进入该方法。graph.py:25 在建图时 create\_chat\_model 读取配置 A；service.py:232 execute 在路由结束后另建业务模型，model\_config.py:160-168 没有 current\_model 就重读数据库。交错：用户启动本地 A 的一轮并完成 router；管理员 save\_configuration 提交云端 B；业务节点 create\_chat\_model 获取 B，当前轮业务消息随之发往 B。conversations/streaming.py:112-114 仅保护主对话入口，不能保护这两个现有公开入口。源码静态推演，未运行并发复现。

</details>

#### [medium] 连接探测失败与请求预算缺少回归断言

当前已检查测试只断言成功提示；未验证探测超时、供应商错误正文不回显、禁止重定向、固定八 token 请求预算及五秒限流。这些是新管理员网络探测入口的重要边界，建议使用受控 HTTP 夹具或 MockTransport 补充失败分支和请求参数断言。

- 问题 ID：test-coverage-1
- 位置：backend/scripts/check\_model\_config\_live\_ui.py:60
- 状态：已处置（reconciled）
- 处理说明：只读复核补充后的 ConnectionProbeTests：实际 SDK 与 MockTransport 检查 302 不跟随、401/ReadTimeout 原文脱敏、固定短提示和 8 token、8 秒传输时限、单次请求；数据库脚本补真实 Redis 200 后 429、AsyncMock assert\_awaited\_once 及缓存故障 503。原测试缺口已补齐。另核对 check\_model\_runtime\_scope.py 真实本地 HTTP、连续两个 asyncio.run、轮次快照与所有客户端关闭断言。执行通过证据由主执行器提供，本探针复核源码未重跑。

<details>
<summary>代码依据与验证记录（展开）</summary>

本轮检查 check\_model\_configuration.py 全部四个用例、check\_model\_config\_database.py 全流程、check\_model\_config\_live\_ui.py 全流程、check\_settings\_boundary.py 及 check\_prompt\_catalog.py。live\_ui 只在云端卡执行一次成功探测；其余脚本均不调用 test\_connection 或 /model-config/test。生产 model\_config.test\_connection 明确约束 timeout(12)、follow\_redirects=False、max\_retries=0、max\_tokens=8 及通用错误消息；router.test\_model\_configuration 明确 nx=True, ex=5 和 429/503 失败响应。静态核对，未执行变异测试。

</details>


reconciliation：total=2 / done=2 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

- 模式 worktree，base=65ed92d772d0d49263c294baf80a54c0c2077ee6；目标为工作区，包含本轮新增文件。review-snapshot.json 固定文件哈希。
- 当前仓库有大量本轮开始前的已暂存/未暂存开发，快照不表示这些文件全部被本轮审查。实际范围为模型配置的模型/schema/repository/service/router、RAG工厂与对话快照、Agent公开入口及提示词接线、Settings环境边界、提示词目录/加载器、模型配置/用量前端与client-config。
- 仅审本轮变更，未审完整历史项目；不声称所有遗留问题已清理。独立影响探针跳过，调用链已纳入行为审查。
- 真实Ollama与新供应商端点没有实测；本轮浏览器模型响应为受控夹具，权限与配置确实经过HTTP/PostgreSQL/Redis。

## 4. 测试与验收

静态测试质量：检查本轮check_model_configuration、check_model_config_database、check_model_config_live_ui、check_settings_boundary、check_prompt_catalog、check_model_runtime_scope及相关回归。缺少连接探测失败断言的问题已按探针记录补齐。增量行/分支覆盖率均未测量，没有对应覆盖率报告；不填0或100。

验收：网页两套模型配置与切换、密钥不回显、事务权限及并发、环境去前缀与中文分组、会话/输入配置实际加载、提示词集中、前端约束绑定、模型/用量去重复标题及公共padding均有对应源码和测试。全站每个旧页面重新视觉验收、真实Ollama完整工具能力、在线提示词管理和费用核算不在已验证范围。证据细分见 docs/p8-learning-progress.md 最新批次。
