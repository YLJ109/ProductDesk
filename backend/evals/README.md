# 中文售后评测 v1

固定数据 `after-sales-v1.json`：15 篇官方摘要/原创演练资料、2 篇边界资料；15 个开发问题、15 个保留问题、4 个无答案问题、2 个边界问题。问题及标签由助手拟定，尚未经过独立人工标注。开发/保留问句不同，但来自同一小语料，不代表跨领域泛化。

在 backend 运行（真实外部调用，会产生供应商费用）：

```powershell
uv run python -X utf8 -m scripts.evaluate_after_sales --run
uv run python -X utf8 -m scripts.benchmark_models --run --retrieval-report evals/results/<实验编号>/result.json
uv run python -X utf8 -m scripts.check_backup_restore --current-corpus
```

检索报告包含文档级 Recall@3、MRR@3、实际父片段上下文与查询耗时。先预热问题向量，因此延迟是缓存后的 Milvus 查询耗时，不是用户端完整响应时间。每组使用独立集合、最后删除本次随机数据库；边界检查验证版本候选过滤，不替代真实权限接口测试。

三个配置同时修改切片/候选数量，属于组合对照，不能分别归因每个参数。RRF 是混合召回排名融合，不是神经语义重排。默认配置保持不变；可通过 `RAG_FETCH_MULTIPLIER` 与 `RAG_RRF_K` 调整候选量和融合常数。改变切分需重建索引，不能只调查询参数。

回答检查区分：请求完成率、引用编号合法性、关键词覆盖代理、人工语义审核。无引用与越界引用分开记录。编号合法不代表陈述被来源支持；关键词覆盖不是正确率。新报告复用实际父片段；兼容旧报告时显式标记 `document_fulltext_proxy`，不能用于端到端 RAG 质量结论。真实模型实验最多 12 个短负载请求加 6 个回答，各45秒截止，短负载256/回答默认1024输出tokens；记录失败、不重复试到成功。`completed` 顶层表示实验结束，不表示请求全成功。

本次 `results/` 仅保留公开摘要/原创演练问题与输出，无客户资料、密钥或服务地址。其他实验结果提交前必须审查；恢复备份始终位于被忽略的 test-artifacts。原始结果不可事后改写，补充解读见 `answer-review.json`。运行后数据集只改了 notes 的标注来源说明，原 SHA 与当前 SHA 均保留在该解读中。

## 预算配置

持久会话两种模式每轮共享 `MODEL_TURN_BUDGET_UNITS=64000`。单位是输入序列化UTF-8字节、预留输出tokens和包装余量之和，不是实际token数。改写、Agent工具循环与最终回答共用预算，失败不退还预留，绑定输出上限高于默认值时按较高者计。

2026-12-03修正输入估算：通过LangChain公开消息转换接口，只计模型可见消息与调用参数（含工具定义），不计ToolMessage.artifact引用附件、消息ID、供应商用量与调试元数据。相同正文附带较大的引用预览不再导致误拦截；真实正文、工具参数、输出上限与累计多次调用仍受预算约束。单位仍为保守估算，不是精确token计数。超限日志`model_budget_rejected`仅记录已接受调用数、已预留单位、下一次输入字节/输出上限及总上限，不含消息正文或凭据。

`MODEL_TOKEN_PRICES` 按 `供应商/模型` 映射到 `[每百万输入token单价, 每百万输出token单价]`；价格及 `MODEL_TURN_MAX_COST` 必须使用同一币种。默认无单价、无金额上限，只启用单位预算；配置金额上限却缺价格时拒绝调用。实际费用仅在供应商回报用量且配置价格时可算，否则为未知，不能记零。预留是应用层估算，不是供应商账单硬封顶，不覆盖账号外调用、embedding或旧非持久问答入口，也不是空间/月度总额度。

真实资料恢复只读拷贝当前发布正文到隔离 JSONB 快照表及原始/解析文件，然后执行整库与文件备份恢复、摘要/hash对比。它验证当前资料字节规模的恢复，并非完整业务关系快照或全语料向量重建；文件归档与回读已改为磁盘流式摘要；父正文JSON快照仍按当前规模在内存处理，不据此宣称大库容量。

## v2 挑战集与回答检查（2026-12-03）

`after-sales-v2.json`保留v1的17份资料和36题原始标注，新增12个开发题及12个保留题，共60题。覆盖型号混淆、操作系统版本、否定问法、未知错误码、多轮指代、资料生效版本、服务承诺、引用支持与草稿确认边界。6个多轮题保存历史；新增事实标签明确来源，所有标签仍待独立人工复核，不能称人工金标准。六个回答抽样题预先固定，不依据结果挑题。

```powershell
# 只校验，不启动Docker或调用外部服务
uv run python -X utf8 -m scripts.evaluate_after_sales --dataset evals/after-sales-v2.json --validate-only

# 真实检索对照，需要本地Milvus和既有embedding配置
uv run python -X utf8 -m scripts.evaluate_after_sales --dataset evals/after-sales-v2.json --run

# 用上一条生成的新检索报告，最多6个回答，不重复跑12个并发请求
uv run python -X utf8 -m scripts.benchmark_models --run --answers-only --dataset evals/after-sales-v2.json --retrieval-report evals/results/<新实验编号>/result.json
```

检索报告记录`retrieval_history_policy=raw_question_only_no_rewrite`，多轮题默认只检索当前问句，作为追问改写的待优化基线；`standalone_query_reference`是标注参考，不能偷偷当模型实际改写结果。回答实验将历史传给同一回答提示模板，但这不代表已经测过问题改写或完整HTTP/Agent链路。

回答运行前校验数据集版本、SHA256、抽样完整性及资料范围；不匹配时在加载模型和任何请求前拒绝。缺实际`retrieved_context`默认失败；只有显式`--allow-fulltext-proxy`才允许全文代理，报告始终标为`document_fulltext_proxy`，不得混报端到端结果。旧报告原SHA与当前v1文件不一致时需重新做检索，不能绕过哈希检查。`evaluate_after_sales --answers`也走此受控回答入口，先结束隔离检索清理再调用模型。

并发短负载仍用256输出tokens；回答默认1024，可用`--answer-max-tokens`在128至4096内调整。均受既有总预留预算和45秒单次截止限制，无隐式重试。空检索上下文复用生产无资料回复，不额外调用模型。失败保留已收到的部分文字，只保存异常类型、不写异常文本；实际费用缺失时保持未知。

结果区分请求`status`、`finish_reason`、`truncated`、`generation_complete`与引用编号检查。`stop`只说明模型正常结束生成，不证明事实完整；未知结束原因保持null，达到输出上限标截断。`semantic_support=null`及`human_review_status=pending`保留人工复核位置，关键词覆盖只是代理指标，空关键词不记0或1。`completed=true`只表示评测脚本结束，不能当全部请求成功。


## v3 来源边界验证（2026-12-03）

`after-sales-v3.json`沿用17份语料及60道旧题，另加开发/保留各6题，只选择新的6题回答。冻结见`results/grounding-v3-freeze.json`。旧holdout已被观察，整体holdout统计不再作为独立验收；新六题也只是同语料近分布验证。v3末尾annotation的24/36为继承v2历史口径，当前新增12/沿用60/总72以`results/grounding-v3-review.json`补充元数据为准；保留实际运行输入不回写。

执行方式与v2相同，`--dataset evals/after-sales-v3.json`；真实调用必须显式`--run`。本次真实检索与6回答已完成；严格无依据细节验收未通过，不能把stop与编号合法解释为正确率。详细证据和下一步见`docs/p9-grounding-v3.md`。


## P9收尾：结构化来源与证据摘录

最终入口为`docs/p9-closeout.md`，数据集`after-sales-v6.json`共90题、固定6道新回答题。v4短提示依然出现扩写，v5首次硬校验保守拒绝部分输出，均保留原始结果。v6改用结构化`number/title/content`来源，避免正文伪编号和标题冒充正文；知识回答展示前验证原文段落和归属，不能匹配时安全拒绝。最终6请求完成，5份摘录通过、1份跨行不合规摘录被拒绝；不是100%正确率。`raw_answer`仅用于公开评测记录，产品展示使用校验后的`answer`，两者不混报。

新检索报告保存与生产相同的结构化上下文；旧平面格式报告仍可读取，但新的硬校验拒绝展示其未经结构化确认的生成文本，复验请重新检索。显式允许全文代理时也结构化编码并保留proxy标记，不当实际父片段实验。

成本工具`quote_model_cost`使用版本化公开价目，必须显式模式，只做场景估算；真实账单未知不记零。恢复可选`check_backup_restore --current-corpus --rebuild-vectors`会调用既有embedding，最多200父片段/1MiB正文并清理随机Milvus库；embedding客户端仍沿用既有重试配置，不把聊天无重试扩大到所有服务。
