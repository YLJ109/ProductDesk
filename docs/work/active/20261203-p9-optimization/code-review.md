# 代码审查 · P9四项优化

> slug: `20261203-p9-optimization` · 工作区本地交付

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

本轮测试由主执行器实际运行：364项pytest＋79子测试、7项真实隔离集成、Ruff/前端格式/类型与构建、九组状态与审批UI模拟回归通过。CI未远程运行。最后同步回答引用接线变更经12项相关测试与Ruff通过。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 0 | 2 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| repo-guard | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 通过 | 0 | 0 | 1 | 0 |  |

### 问题详情

#### [medium] 预算预留忽略单次调用绑定的输出上限

静态推演：运行时模型配置 max\_tokens=8、改写上限为256时，改写请求仍仅预留8个输出token；生成上限与费用预留不一致。应使用 invocation\_params 中实际生效的 max\_tokens/max\_completion\_tokens，覆盖低默认上限、高改写上限的测试。

- 问题 ID：behavior-review-1
- 位置：backend/app/modules/conversations/usage.py:92
- 状态：已处置（reconciled）
- 处理说明：快照971bb3f定向静态复核：usage.py:92-95按实际 invocation\_params 的 max\_tokens/max\_completion\_tokens 与默认值最大者预留；answer.py 对 ModelBudgetExceeded 独立重抛，避免降级吞掉。test\_bound\_output\_limit\_is\_reserved 覆盖默认8/绑定1024且预算900的拒绝边界。本探针未执行测试。

<details>
<summary>代码依据与验证记录（展开）</summary>

streaming.py 创建 ModelUsageRecorder 时只传 runtime.connection.max\_tokens；usage.py:83-92 回调将 invocation\_params 计入输入大小，却仍以 self.max\_output\_tokens 预留输出。answer.py:188 明确 bind(max\_tokens=settings.rag\_rewrite\_max\_tokens)；config.py:150 改写默认256且允许32～1024，platform/schemas.py:113 模型配置允许8。已安装 langchain\_core/language\_models/chat\_models.py:964-986 显示 on\_chat\_model\_start 先于 \_astream 调用，并接收 invocation\_params；langchain\_openai/chat\_models/base.py:3915-3931 处理 max\_tokens 与 max\_completion\_tokens。尚未执行本探针动态复现，风险是预留边界错误，实际账单超额未测。

</details>

#### [medium] 回答实验用整篇文档替换实际检索父片段

静态推演：文档分为多个父片段且只命中其中一个时，实验仍将全文交给模型，使未检索到的信息进入回答，不能据此归因当前RAG检索后的事实覆盖。应保存并复用实际命中父正文，或明确标为文档全文上下文实验。

- 问题 ID：behavior-review-2
- 位置：backend/scripts/benchmark\_models.py:108
- 状态：已处置（reconciled）
- 处理说明：快照971bb3f定向静态复核：evaluate\_after\_sales.py:173-174保存每例实际retrieved\_context，benchmark\_models.py:113-118优先复用且记录context\_scope；旧报告兼容路径标为document\_fulltext\_proxy，evals/README.md与docs/p9-optimization-progress.md:44明确本次全文代理实验不是生产父片段端到端准确率。保留历史实验范围而未虚称重跑。

<details>
<summary>代码依据与验证记录（展开）</summary>

evaluate\_after\_sales.py 从 children 去重父编号后截取3项，以 parent\_map\[p\]\[1\] 拼接检索上下文；结果 rows 只存 found 文档ID。benchmark\_models.py:108-110 根据该ID取 documents\[d\]\['text'\] 全文，改变实际提供模型的上下文。docs/p9-optimization-progress.md 要求真实回答测关键事实覆盖与引用合法性，评测应保持被测检索链输入一致。

</details>

#### [medium] 回答评测缺少引用合法性验证

计划要求测量引用合法性，但当前回答结果仅计算关键词覆盖，没有检查回答引用编号是否属于本次上下文。因此包含正确关键词却虚构\[99\]来源的回答不会被自动识别。建议提取引用编号并对照实际提供来源，区分无引用、越界引用与合法引用，并补离线边界用例；该指标仍不能证明引用内容支持结论。

- 问题 ID：test-coverage-1
- 位置：backend/scripts/benchmark\_models.py:113
- 状态：已处置（reconciled）
- 处理说明：静态复核：evaluate\_after\_sales.py:49–58 新增引用编号指标；benchmark\_models.py:119 和 evaluate\_after\_sales.py:222–224 均按实际上下文来源数记录 citation\_check。test\_evaluation\_budget.py:132–137 验证99越界、无引用、合法编号，能区分原发现中的错误行为。同步核对绑定输出上限1024对配置8的预算拒绝及过采样去重回归。测试运行由主执行器提供，本探针未执行；覆盖率未测量。

<details>
<summary>代码依据与验证记录（展开）</summary>

docs/p9-optimization-progress.md 实施顺序第1项明确“真实回答测关键事实覆盖与引用合法性”。backend/scripts/benchmark\_models.py:108–118 构造编号上下文后仅计算 term\_coverage\_proxy；backend/scripts/evaluate\_after\_sales.py:201–211 同样只计算关键词覆盖并标 needs\_human\_review。backend/tests/unit/test\_evaluation\_budget.py 已检查的指标/标签测试未覆盖回答引用。静态推演错误行为为答案含所有 required\_terms 但引用\[99\]，关键词评分仍满分且无引用异常字段。

</details>

#### [medium] 回答实验以整篇文档替代实际召回父片段。

传入检索报告时根据 found 文档编号读取原始全文，可能补回检索没有命中的事实，使词覆盖代理指标无法代表所选检索配置端到端表现。应保存并传递实际召回上下文，或把实验明确标成全文上下文的独立模型测试。

- 问题 ID：impact-analysis-1
- 位置：backend/scripts/benchmark\_models.py:116
- 状态：已处置（reconciled）
- 处理说明：evaluate\_after\_sales.py:174 保存实际 retrieved\_context；benchmark\_models.py:113-118 优先使用并标记 retrieved\_parent\_chunks，旧报告回退显式标记 document\_fulltext\_proxy；evals/README.md 与 P9 证据明确历史结果不代表端到端准确率。已对最新工作树静态复核。

<details>
<summary>代码依据与验证记录（展开）</summary>

evaluate\_after\_sales.py 以 parent\_map\[p\]\[1\] 构造实际父片段上下文，但报告 rows 只保存 found 文档编号；benchmark\_models.py 从 documents\[d\]\[text\] 构建回答上下文。新调用路径 benchmark(...report\_path) -&gt; request 完全绕过截取的父片段内容；静态确认，无额外模型调用。 修复复核：新报告实际父片段进入同一 request 调用，历史报告代理边界在结果及文档显式保留；未补造历史模型测试。

</details>


reconciliation：total=0 / done=0 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

模式worktree，base为5a2c241（完整ID见review-snapshot.json），包含git diff及未跟踪新增源码、数据与文档。探针只读审查预算、检索、评测、会话状态、恢复脚本及测试。模型稳定性、生产容量、全业务关系恢复和全语料向量重建未通过本批验收，也未被声称通过。未测量增量行/分支覆盖率，无伪造数值。

## 4. 测试与验收

1. 固定中文评测工具与36问题数据集：通过；独立人工标签质量未验证。
2. 切分/混合融合组合对照与可调候选量：通过；开发集打平保留默认，不主张上线收益。
3. 聊天状态按会话/审批拆分：通过；构建、浏览器模拟与桌面/手机截图核对。
4. 并发实验、预算接线、当前真实资料规模恢复：通过；真实请求有超时及截断，价格缺省未知，非生产容量或硬账单保证。
5. 启动与Agent详细图：已实施，服务在收尾重载；图片已目视核对。

详细实测及可复现命令见 docs/p9-optimization-progress.md 与 backend/evals/README.md。本批为工程与实验交付，未将未验证的稳定性/效果目标作为已通过验收项。
