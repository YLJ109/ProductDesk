# 代码审查 · P9 本地收尾

> slug: `20261203-p9-closeout` · worktree，未提交推送

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

| 验证项 | 状态 | 证据 |
|---|---|---|
| 格式、类型、构建与离线回归 | 通过 | check_code_quality；416项pytest＋79子测试，463个Python文件格式 |
| PostgreSQL/Redis集成 | 通过 | 7项；首次原生Redis6380不可用导致1失败，随后独立临时Redis通过并清理，原配置未改 |
| 最终真实RAG | 完成并达到展示保护范围 | v6新6题，5份来源匹配摘录、1份不合规原始输出被拒绝；不是6题全对 |
| 真实Agent图和工具封装 | 通过限定检查 | 真实模型3调用、资料工具1调用；公开检索替身，不是DB/HTTP/RBAC/建单验收 |
| 当前全部资料恢复 | 通过限定检查 | 42篇/144父/84文件恢复hash一致，476子向量逐父元数据核对 |
| 独立人工语义/稳定容量/账单/部署 | 未验证 | 不由短样本、匹配校验或构建替代 |

本轮工程与有限实验收尾，不承诺生产准确率或SLA。旧纯提示词实验失败保留，采用源自程序校验的保守摘录，牺牲自由表述和正文逐字流式。最终核验前不直接展示模型原始文本；产品、闲聊与草稿审批语义保留。既有进程未重启，虚拟机未操作。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 1 | 2 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| repo-guard | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 通过 | 0 | 0 | 0 | 0 |  |

### 问题详情

#### [high] 正文中的编号行可被误认为真实来源

静态推演：实际仅有来源1，其正文含换行\[99\]示例及下一行内容时，模型可用source=99引用下一行，校验仍接受并展示\[99\]，产生不存在的来源。应以服务器生成的结构化来源集合校验，不能从包含任意文档正文的拼接文本重新识别可信来源边界。

- 问题 ID：behavior-review-1
- 位置：backend/app/modules/rag/grounding.py:21
- 状态：已处置（reconciled）
- 处理说明：静态复核新encode\_sources以JSON将可信number与任意正文隔离，render\_grounded\_answer只从sources数组的number建映射；正文\[99\]不会生成来源，旧平面格式失败关闭。生产format\_sources、Agent知识分支和评测输出均切换结构化编码。新增编号注入回归覆盖原反例。

<details>
<summary>代码依据与验证记录（展开）</summary>

完整方法声明 backend/app/modules/rag/grounding.py:9 def render\_grounded\_answer(raw: str, context: str) -&gt; str；10行契约为‘只接受完整原文段落与当前编号；格式、归属或范围不符时整体拒绝’。可达输入context='\[1\] 文档标题<br>普通正文<br>\[99\] 示例小节<br>先确认型号。'，raw为excerpts:\[{source:99,text:'先确认型号。'}\]的合法JSON。21行正则把正文\[99\]识别为新来源，25行建集合，34行通过，37行输出\[99\]。知识检索format\_sources直接拼接上传正文而未转义编号行；answer.py同步/流式及agent/service.py知识分支均调用此方法，因此可达公开回答边界。静态推演，未运行复现。

</details>

#### [medium] 硬校验接受仅标题摘录

模型输出source=1、text=文档标题时，标题也在允许集合内，会被当作核验通过的完整正文展示；输出契约明确要求不抄标题。应将来源标题与正文分离，仅允许正文段落。

- 问题 ID：behavior-review-2
- 位置：backend/app/modules/rag/grounding.py:25
- 状态：已处置（reconciled）
- 处理说明：静态复核匹配集合仅来自content.splitlines，独立title不参与校验；标题摘录反例被新增回归覆盖。模型句中摘录仅能匹配唯一原文段落，最终恢复完整段落，保留条件与否定；不接受自由扩写。

<details>
<summary>代码依据与验证记录（展开）</summary>

prompts.toml grounded\_output\_contract要求‘逐字复制整行……不抄标题’。format\_sources格式为\[编号\] 标题换行正文，grounding.py:21将编号后的标题纳入match\[2\]，25行splitlines集合同时包含标题和正文。输入context='\[1\] 卡纸规范<br>看不清时停止。'，raw为excerpts:\[{source:1,text:'卡纸规范'}\]的合法JSON会通过34行并输出标题；benchmark依此设置grounding\_accepted=true。静态推演，未运行复现。

</details>

#### [medium] Markdown转义未阻止已有编号被转换为引用按钮

静态推演：来源1原文包含字面\[2\]且本轮另有真实来源2时，后端输出的转义括号会被MarkdownIt解转义，前端text renderer仍把它变成指向来源2的按钮。Python引用正则测试通过并不能证明界面无伪引用。应在Markdown解析前保留字面编号身份，或让引用按钮只处理可信独立标记，并增加真实渲染器回归。

- 问题 ID：behavior-review-3
- 位置：backend/app/modules/rag/grounding.py:56
- 状态：已处置（reconciled）
- 处理说明：静态复核grounding.py将正文方括号替换为全角［］，只有服务端追加的真实引用使用ASCII\[n\]；MarkdownIt不会把全角方括号归一化为ASCII，chatMarkdown.ts引用正则因而不能匹配正文伪编号。新增回归检查无ASCII\[99\]。主执行器另报告实际chatMarkdown.ts/MarkdownIt渲染环境同时存在来源1/2，仅生成来源1按钮；本探针未重跑该验证。同步补查费用quote对未完成或空samples报告拒绝，缺usage保持未知，无新增问题。 最终补查html.escape(text, quote=False)先转义正文&amp;及尖括号，再替换方括号，实体无法在单次Markdown实体解析中还原为ASCII引用；追加实体字面测试。主执行器报告三类真实渲染验证通过，无新增模型调用；探针保持静态复核范围。

<details>
<summary>代码依据与验证记录（展开）</summary>

grounding.py:56将原文\[2\]编码为\\\[2\\\]。frontend/src/utils/chatMarkdown.ts:22-30调用默认text renderer后，对所有\[数字\]匹配并在env.sources包含该编号时生成按钮。安装版frontend/node\_modules/markdown-it/dist/markdown-it.cjs.js:3370-3374 escape把转义字符写为text\_special内容，1926-1950 text\_join转换并合并为text，故到自定义renderer时反斜杠身份已丢失。可达输入来源1content=正文中的\[2\]只是示例编号。，来源2为任意另一资料；核验来源1摘录会被界面附加来源2按钮。新增test\_source\_brackets\_cannot\_become\_display\_citations仅测试Python字符串正则，未经过该前端路径。静态推演，未运行渲染测试。

</details>

#### [medium] 新增向量恢复演练缺少上限及失败清理回归

当前测试仅覆盖文件归档，未覆盖check\_vectors的200父片段/1MiB调用保护与异常后恢复配置、删除随机库。建议用离线替身检查201条或超1MiB在创建客户端前拒绝，并模拟重建失败断言原配置恢复且只清理本轮随机库。

- 问题 ID：test-coverage-1
- 位置：backend/scripts/check\_restored\_vectors.py:20
- 状态：已处置（reconciled）
- 处理说明：backend/tests/unit/test\_recovery\_streaming.py新增0/201条及超1MiB输入在MilvusClient创建前拒绝断言；模拟索引写入失败，核对业务数据库配置恢复、随机recovery\_库与owned\_collection定向删除、两个客户端关闭。静态复核断言未绕过check\_vectors实际保护和finally流程，能发现原缺口所述错误。未执行测试。

<details>
<summary>代码依据与验证记录（展开）</summary>

已静态读取backend/tests/unit/test\_recovery\_streaming.py两个测试，并在backend/tests及已知相关scripts范围检索check\_vectors/check\_restored\_vectors未找到对应断言。backend/scripts/check\_restored\_vectors.py:20-22新增外部调用规模保护，finally分支恢复settings.milvus\_database并删除随机数据库；遗漏保护或异常清理的错误实现不被当前归档测试发现。

</details>


reconciliation：total=1 / done=1 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

worktree，base=0214a27b0490994754368f962986f311512cfcfd。当前源码与未跟踪文件见review-snapshot.json。旧工作区budget、frontend状态等已审查差异复用前轮证据，本轮检查grounding/answer/agent/retrieval/prompts、评测及恢复/成本工具与对应测试、说明文档。三个独立探针静态复核，主执行器另行运行真实/离线检查。

影响追踪：format_sources供普通问答、流式、资料工具使用，内容编码改结构化JSON但HTTP来源schema不变；generate_answer/stream_answer共用校验，Agent知识节点复用。固定SystemMessage避免JSON花括号参与模板解释；其余用户/历史模板保留。没有数据库迁移、权限/审批字段变更或新部署密钥。生产模型、系统网络、默认检索参数不变。源码应用需正常发布，不热改既有进程。

性能取舍：知识正文校验前缓存，首次正文延后，不能沿用旧逐字首段性能承诺。来源/最终事件顺序保持。文件归档磁盘流式，父正文快照仍在当前规模内存处理，向量演练上限200父/1MiB；不宣称大规模容量。原恢复报告total只含SQL/文件前段，汇总明确纠正，向量141.108秒另计，不能声称全恢复30秒或120秒达标。

## 4. 测试与验收

覆盖率未测量，不填0；静态测试质量检查和416项回归不等同覆盖率达标。原文正/反条件、错来源、正文编号注入、标题排除、正文方括号、失败流零泄露、恢复规模上限/失败清理、价目档位/未知值均有测试。实际请求、stop、原文匹配及人工语义判断分开报告。

原始报告保留，汇总backend/evals/results/p9-closeout-review.json记录SHA256。价格为明确区域/模式的公开标价场景估算，不写生产实际价格，账单未知；embedding不混计聊天token。当前全部恢复父正文索引只核对存在和来源元数据，不称语义命中率、全业务关系或工作流恢复验收。

交付入口docs/p9-closeout.md。后续生产发布、独立人工审核和持续容量属于明确保留边界，不反向改写为本轮已通过。
