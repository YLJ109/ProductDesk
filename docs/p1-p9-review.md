# P1–P9 代码与方案审查

> 后续更新：用户已授权实施 P1–P4 修复，见 [修复结果](p1-p4-repair-results.md)。下文的“仅方案/未修改”是首轮审查时状态；A05/A06 的资源隔离限制仍未完全关闭。P5–P9 继续由用户编写。

核对日期：2026-11-29。对象：当前工作区，包含用户未提交的修改。

## 范围与结论

按用户最新指令，本轮只交付审查和开发文档。P5–P9 代码由用户编写，不代写；本轮尝试的源码简化和新增向量测试已撤回。上一轮已授权的 parser 文件合并、测试脚本移动保留。

这是覆盖各阶段的首轮静态审查与重点验证，不是“已找到所有问题”的保证。P1–P4 的历史本机验收不等于生产验收；P5 有切分与客户端代码但无完整闭环；P6–P9 尚未实现，只评估方案缺口。

读取了产品服务/仓储、认证服务/依赖、成员权限、上传/预览、任务领取/心跳/完成/重试、解析/切分/向量客户端、配置/日志/队列入口，以及前端请求封装、预览轮询、基础弹窗/选择器。未逐行审计全部文件；未做数据库并发、真实外部服务、压测、备份恢复或全站浏览器回归。

结论：保持模块化单体，减少多余转换；优先用标准库和成熟库，但事务、权限、版本一致性仍由项目负责。不要再次大范围搬目录，也不要先搭通用 Agent/RAG 框架。

## 已确认问题和改进点

优先级：高＝影响可靠恢复/上线边界；中＝影响配置、维护或后续正确性；低＝局部简化。状态均以本节为准。

| 编号 | 阶段 / 优先级 | 位置与触发条件 | 影响、建议与状态 |
| --- | --- | --- | --- |
| A01 | 全阶段 / 中 | development-plan 原接续点同时出现“切分通过”和“递归待修复”、“依赖未安装” | 容易恢复到旧任务。本轮更新当前状态，旧接续点归档；后续历史记录不作为当前待办。文档已修复 |
| A02 | P4 / 低 | rag/parser.py 的 TextDocumentLoader：bytes→Document→ParsedBlock | 当前仅转换一段已读入内存的文本，自定义 BaseLoader 没有复用收益。建议直接标准库 decode，再构造 ParsedDocument；保留 BOM、无效编码、空白、空字符检查。仅建议，源码未改 |
| A03 | P5 / 中 | rag/embeddings.py：模块级 settings，且 str(embedding_api_base) 接受 None | 配置未填时生成字符串 None，错误晚暴露；测试/配置重新加载也难替换。建议函数内取配置，在功能入口检查所选服务的地址、密钥、模型，未启用功能不阻断整个 API 启动。仅建议 |
| A04 | P4 / 高 | knowledge/services/document.py、services/job.py 提交后投递失败只记录日志；celery_app 的 Beat 仅注册超时扫描 | 上传或重试仍返回 queued，但自动补投未接入。现有 redispatch_parse_jobs 脚本是人工补偿。建议用现有 queued 数据作为待投递事实，增加有时间门槛的定时补投，先不新增独立 Outbox 表；保留原子领取，接受消息重复。仅方案 |
| A05 | P4 / 高 | MinerU get_batch 自动下载 ZIP；本地 SDK 0.2.5 _zip.parse_zip 对成员逐个 zf.read，并保留图片等内容 | max_parsed_bytes 在产物保存/读取阶段才生效，不限制 SDK 下载和解压时内存。大结果可能耗尽 Worker 内存。部署隔离解析 Worker 并设置资源限制；后续核对 SDK 是否提供受限下载选项，不能声称已有。仅方案，未做资源压测 |
| A06 | P4 / 中 | mineru_client 的 deadline 仅在阻塞调用前后检查；submit 上传也在等待计时前 | mineru_max_wait_seconds 不是整个流程的硬超时；上传/下载期间无周期心跳。保留现有限制说明；研究独立任务续期或可中断执行边界后，才考虑切换 extract。不能只把超时调大当修复 |
| A07 | P4 / 中 | knowledge/services/processing.py 在 try 前读取任务输入，complete_parse_job 也在 try 后 | 输入不变量异常或完成阶段异常没有即时失败收尾，需依赖后续超时扫描；数据库提交结果不确定时可能留下产物。应区分“明确失败”和“提交结果未知”，做重查/对账；不能 catch 所有异常后删除文件。仅方案 |
| A08 | P4 / 中 | knowledge/services/document.py 在 session.begin 中校验 PDF 和保存文件 | 文件处理占用事务/连接时间，慢磁盘或复杂 PDF 放大压力。候选流程：短事务鉴权→暂存/校验→短事务重新鉴权及写记录→投递；必须明确暂存清理和提交不确定性。未做性能复现，属结构性风险 |
| A09 | P2 / 低 | auth/repositories/passwords.py record_password_failure 的必填 int 参数仍判断 None，兜底读取 password_setup_ttl_seconds | 错把设置密码票据 TTL 用作失败计数 TTL；当前服务显式传正确值，正常路径不触发。删死分支，或明确 Optional 并使用正确配置，二选一。仅建议 |
| A10 | P2 / 上线加固 | codes.py 按邮箱限制发送；challenge 按邮箱/浏览器限流；本次未见统一入口/IP限流配置 | 换邮箱/浏览器可绕开局部限流消耗邮件/哈希资源。发布前补边缘/网关限流与代理信任边界；不要为了少写代码贸然替换已有会话系统。未执行滥用测试 |
| A11 | P4/P5 / 中 | DocumentVersion 已预留 chunked_object_key/chunking_profile，但写入流程未接入；解析完成仍显示 parsing，Job 则 succeeded | 前端必须同时解释两个状态。P5 接入前确定解析、索引、发布的状态契约；兼容字段没有消费者时不要新增文件产物来“用上字段”。变更通过新迁移，不能改写已应用迁移 |
| A12 | P5 / 功能缺口 | 未见 Milvus 入库/查询、发布版本切换、RAG API、引用回答闭环 | 不是库调用错误，而是未完成。必须补齐服务端空间/知识库过滤、索引配置标识、重试策略、引用回查，详见改造计划 |
| A13 | P4 前端 / 中 | DocumentPreviewDialog.vue 一次加载全文并同步 markdown.render；预览大小由后端产物上限约束 | 大正文可能卡住主线程。先实测大文档，再按块懒渲染/分页；保留禁止原始 HTML、禁外部图片与迟到响应隔离。不能因用了 markdown-it 就认定无性能问题 |
| A14 | P8 / 功能缺口 | 当前仅见 deploy/milvus 的 Compose，未见完整应用部署/CI工作流 | 需要 API、Worker、维护 Worker、Beat、前端、依赖服务配置与健康检查，以及迁移、备份恢复证据。只生成配置文件不算交付完成 |
| A15 | 工程 / 低 | Ruff 报 knowledge/schemas/document.py 与 scripts/assign_legacy_products.py 的导入排序问题 | 不影响本次前端构建。原样保留，列入后续格式修复，不用它夸大业务风险 |

P1 产品查询已看到 workspace_id 过滤、更新版本条件、同空间 SKU 冲突处理；P3 已看到有效成员检查及成员变更锁空间。本轮没有证据把这些代码判为需要整体重写。并发撤权时“已在执行的请求何时失效”仍须定义契约并用并发测试验证，不能仅凭静态阅读承诺立即终止全部请求。

## MinerU：直接用库是否能减少代码

已核对本机 mineru-open-sdk 0.2.5 源码及官方 README。项目已经使用 SDK 的 submit/get_batch，没有自写上传协议或 ZIP 解析。

- extract(source, model="vlm", timeout=...) 是真实存在的同步便利接口，可用于不需要任务续期的简单脚本。
- 当前签名没有 heartbeat/progress 回调。直接替换 Worker 调用会丢失等待期间续期及执行权检查。
- 本机 _wait_batch 在所有结果为 done/failed 时返回；extract 返回首项，不能因为调用 extract 就省略结果状态和空正文检查。空结果列表处理也需要专项验证。
- timeout 为轮询等待参数，不是上传、下载、解压全链路强制中断。
- 因此当前保留 SDK + 一段必要的业务轮询。若坚持后台也只用 extract，应先把续期归属移到任务层，评估并发、数据库会话和取消行为；不能通过删掉续期换取行数。

[官方 SDK 说明](https://raw.githubusercontent.com/opendatalab/MinerU-Ecosystem/main/sdk/python/README.md)。以上版本行为同时来自本机安装源码，不能把远端 main 当成已安装版本。

## 同类项目能借鉴什么

- [Dify 重试任务源码](https://raw.githubusercontent.com/langgenius/dify/main/api/tasks/retry_document_indexing_task.py)：仍有 Celery、租户/用户上下文和索引服务编排。借鉴“任务调用业务服务”，不复制它的平台工厂层和商业功能。
- [RAGFlow Chunker 文档](https://raw.githubusercontent.com/infiniflow/ragflow/main/docs/guides/agent/ingestion_pipeline/configure_chunker_component.md)：区分按标题和按长度切分，后面接索引。借鉴分阶段验收与切分预览，不照搬可视化流水线。
- [LangChain Markdown 切分](https://docs.langchain.com/oss/python/integrations/splitters/markdown_header_metadata_splitter)：现有标题切分后再做长度切分符合库用法；这不保证长表格/代码块完整，也不是已经实现父子检索。
- [Milvus 集成](https://milvus.io/docs/basic_usage_langchain.md)：采用 langchain-milvus 的 add_documents、similarity_search 和过滤参数。不要自己循环调用 Embedding 再造向量存储适配框架。
- [Milvus 全文检索](https://milvus.io/docs/full_text_search_with_langchain.md)：后续 BM25 用内建能力，先有单路基线再评估混合收益。
- [Celery 任务语义](https://docs.celeryq.dev/en/main/userguide/tasks.html)：acks_late 不能替代幂等。现有数据库领取/attempt 检查有价值，不能用一个自动重试装饰器全部替代。
- [LangGraph interrupt](https://docs.langchain.com/oss/python/langgraph/interrupts)：P7 用库的持久化和中断恢复；业务确认、授权和写入去重仍须实现。

部分旧源码链接已失效，本轮采用实际能读取的官方文件；没有声称完整审计 Dify/RAGFlow 全仓库。

## 验证记录与边界

- 前端 npm run build 成功，包含 TypeScript 检查；不是浏览器交互验收。
- 本轮源码简化试验曾通过 18 项文本检查、32 项解析/切分单测、3 项向量模拟测试；用户限定只改文档后，试验代码和新增测试已撤回，不能将这些结果作为最终源码验收。
- 本轮未调用 MinerU、百炼、Ollama；未写数据库、Redis 或 Milvus；未提交 Git。
- 撤回后最终保留源码：21 项文本检查、32 项解析入口/MinerU模拟/切分单测通过；scripts.check_embeddings_live 可导入且未发送请求。文档本地链接检查通过。Ruff 的两项原有导入排序问题仍待处理。
