# 代码审查 · P9 回答依据约束

> slug: `20261203-p9-grounding` · 本地工作区

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

| 验证项 | 状态 | 证据 |
|---|---|---|
| 本地质量检查 | 通过 | 388项pytest及79子测试；Ruff、格式、类型与构建 |
| 真实检索与回答 | 已运行 | 72题检索、固定6题qwen-plus回答，原始JSON保留 |
| 严格无依据细节效果 | 不通过 | impact-analysis-1；拒答后仍扩写资料外例子与解释 |
| 综合助手真实工具链 | 未验证 | 本轮只实际验证RAG回答 |
| 独立人工审核及远端CI | 未运行 | 本轮无提交或推送 |

结论：保留实验代码与失败证据供复核，不放行该效果验收，不宣称P9完成。没有重启现有服务、更新虚拟机或改生产默认参数。提示词变化尚未热更新到既有进程。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 0 | 0 | 1 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| repo-guard | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 通过 | 0 | 1 | 0 | 0 |  |

### 问题详情

#### [low] v3标注元数据仍保留v2题数

当前数据集共72题，本轮新增12题、沿用60题，但annotation仍声明new\_cases=24、previous\_cases=36，未注明这些数字专指v2历史。建议在独立补充元数据中明确v3计数及历史归属；如修改已冻结数据集，应保留旧冻结证据并重新记录哈希，不能悄悄覆盖实验输入。

- 问题 ID：behavior-review-1
- 位置：backend/evals/after-sales-v3.json:1652
- 状态：已处置（reconciled）
- 处理说明：backend/evals/results/grounding-v3-review.json的annotation\_supplement明确v3总72、新增12、沿用60，并解释原嵌入24/36属于v2历史；docs/p9-grounding-v3.md、evals/README.md和P9进度同步说明。采用独立补充元数据，保留原冻结数据及哈希，避免事后改写实验输入。已只读复核补充内容。

<details>
<summary>代码依据与验证记录（展开）</summary>

静态读取after-sales-v3.json确认version=after-sales-v3-grounding、cases含12个v3-\*及60个旧题；1652至1653行却沿用24/36。test\_after\_sales\_quality.py:96断言总数72，现有完整性测试未核对annotation计数。此问题仅涉及元数据口径，未证明影响检索或回答执行。

</details>

#### [high] 严格禁止无依据细节的效果验收未通过

本轮真实RAG回答仍在资料不足时举出资料外按钮、故障提示，另有引用原句归属错误。不得以离线测试、stop或编号合法放行效果验收；需在开发反例收紧回答结构后另用新保留题验证。

- 问题 ID：impact-analysis-1
- 位置：backend/app/prompts.toml:14
- 状态：已处置（reconciled）
- 处理说明：后续20261203-p9-closeout以结构化来源和程序原文校验替代自由扩写展示；最终v6六请求中5份摘录通过、1份不合规输出被保守拒绝，414项离线及真实Agent图验证通过。原v3实验仍为不通过，原始答案不回写；闭环承诺是阻止未经核验知识文本展示，不是模型永不生成错误或人工语义100%准确。证据docs/p9-closeout.md、backend/evals/results/p9-closeout-review.json。

<details>
<summary>代码依据与验证记录（展开）</summary>

本轮目标为逐条事实与步骤得到实际资料支持。backend/evals/results/model\_dd3cc9b3bfb4490bb67d5bf6485ab062/result.json中v3-holdout-00添加含管理的示例路径，01列举资料外Drum End of Life/Replace Drum/Drum Error，02添加Paper Jam，05把仅见于\[2\]的句子归为\[1\]原文。grounding-v3-review.json记录strict\_no\_unsupported\_details\_not\_met；按output-schema验收项未通过计high。未证明这是提示词新增导致的回归，但该修改没有满足本轮效果目标。

</details>


reconciliation：total=1 / done=1 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

worktree，base=0214a27b0490994754368f962986f311512cfcfd。快照见review-snapshot.json。本轮检查prompts.toml、v3数据/冻结、完整性测试及相关文档；其他存量工作区改动复用前轮审查。提示词调用方为rag.answer和agent.service，未改HTTP、数据库、工具签名或审批契约。提示词增加输入长度但仍由既有预算约束；未测量生产并发性能。代理只做静态探针，主执行器另行运行测试与真实评测。

新六题为助手拟定、同语料近分布，不是盲测；没有同题旧提示词对照，配置和问题与上轮不同，不计算改善率。旧holdout已观察，整体指标不作为独立验收。token价格未配置，费用未知。

## 4. 测试与验收

新增测试核对语料、旧题、固定新6题与冻结哈希，不用字符串断言冒充真实质量证据。未测增量覆盖率，无覆盖率数值；不补0。变更主体为提示词与评测数据，未新增可执行生产分支。

格式/类型/构建/离线回归通过；数据校验72题、17资料通过；6请求完成且编号合法通过；严格无依据细节不通过。来源独立人工复核待完成。下一步先在开发反例验证更短的回答结构，另换新保留题，不反复调本轮六题。

详细结果：docs/p9-grounding-v3.md；backend/evals/results/grounding-v3-review.json。
