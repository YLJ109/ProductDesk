# P5 简化调整方案

> 2026-11-29 更新：本文件保留早期方案背景；当前状态以 development-plan.md 为准，后续实施顺序以 [P1–P9 改造方案](p1-p9-refactoring-plan.md) 为准。Embedding 两个客户端已经保存，P5–P9 由用户编写，本轮仅修文档。

日期：2026-11-29。状态：用户已同意，第一步切分简化已实施，其余按下述顺序推进。

## 当前状态纠正（2026-11-29）

用户正在手写Markdown切分，当前保存版本存在旧循环和函数内自调用，测试尚未补content_format；下方10项通过是旧版历史证据。切分文件中转已清理，迁移和兼容字段仍保留。准确接续以development-plan.md当前接续点为准；助手不代写核心源码。

## 先前实施记录（需结合上方当前状态）

- `chunker.py` 只保留 `split_document`：解析块转 LangChain `Document`，调用 `split_documents`，返回原生文档列表。
- 移除未被业务调用的 `TextChunk`、`ChunkedDocument`、`get_chunking_profile` 和 `build_chunked_document`。保留 P4 的 `ParsedBlock` / `ParsedDocument`。
- `page_content` 保存片段正文；`metadata` 保存 `block_index`（原始块编号）、`page_number`（未知为空）、`start_index`（块内字符起点）和 `chunk_index`（整份文档的片段编号）。编号从 0 开始，页码从 1 开始。
- 10 项真实 LangChain 切分测试通过，包含中文标点、长度、重叠、来源位置、空白块、非法参数和数据独立性；不访问数据库或模型服务。
- 兼容性回归通过：解析入口 6 项测试（PDF 为模拟调用）、文本解析 21 项断言；Ruff 与差异空白检查通过。未执行真实 PDF 云端解析或数据库迁移。
- 切分文件存储函数、仓储辅助函数、配置与已应用迁移暂保留，尚未核对真实关联并清理。尚未接入 Worker、Embedding 或 Milvus。

以下表格与目录仍描述整体方案；以本节标记的实际完成范围为准。

## 对照来源

本次核对公开仓库说明、官方教程和指定组件文档，并非对项目源码做完整审计。

| 来源 | 可以借鉴的做法 | 本项目取舍 |
| --- | --- | --- |
| [LangChain RAG From Scratch](https://github.com/langchain-ai/rag-from-scratch) | 按索引、检索、生成逐步学习 | 教学按完整小流程推进，避免每次只增加一个孤立函数 |
| [LangChain 语义搜索教程](https://docs.langchain.com/oss/python/langchain/knowledge-base) | 标准Document携带正文/metadata，split_documents切分，VectorStore负责索引/检索 | 内部处理统一使用Document，减少自定义片段类型与转换 |
| [langchain-milvus](https://github.com/langchain-ai/langchain-milvus)及[官方用法](https://milvus.io/docs/basic_usage_langchain.md) | 向量存储集成支持文档写入、检索和元数据过滤 | 优先使用集成库，不自行维护常规Milvus请求封装 |
| [RAGFlow切分组件文档](https://github.com/infiniflow/ragflow/blob/main/docs/guides/agent/ingestion_pipeline/configure_chunker_component.md) | 解析、切分、索引职责清楚，提供多种切分策略 | 借鉴边界；当前只实现一种切分策略，不引入可视化流水线或插件框架 |

## 调整后的主流程

解析正文 → LangChain Document → split_documents → 向量库集成调用Embedding并写Milvus → 带权限过滤的检索 → 回答及来源引用。

先完成正文到Document及切分的小闭环，再接真实索引和检索。首次流程验证可以使用受控脚本；正式索引涉及云端调用时接现有后台任务基础设施，不让HTTP请求持有数据库事务等待云端完成。

## 现有代码如何处理

| 对象 | 建议 |
| --- | --- |
| P4 ParsedBlock/ParsedDocument、MinerU、预览、解析Job | 保留，避免改变已验收契约 |
| P5 TextChunk/ChunkedDocument | 查清引用后移除内部重复封装；对外HTTP接口仍按需使用Pydantic Schema |
| chunker.py | 收敛成一个清晰入口，将解析块转换为Document后调用split_documents；来源块、页码和字符位置进入metadata |
| get_chunking_profile/build_chunked_document | 不再分别公开；必要的规则标识在索引入口生成一次并记录 |
| chunks JSON存储及其三组公开读写函数 | 不作为必经步骤；正文已存储，可重新切分，片段后续直接交给Milvus。移除前先核实没有真实关联或调用，保留P4 parsed存储及安全边界 |
| mark_document_chunking/attach_chunked_content | 简化流程后按实际持久化需要删减，不提前维护只为独立切分文件设计的状态步骤 |
| 已应用的93e3519997f5迁移及字段 | 不改写、不直接downgrade；两列可空，暂留兼容，确定不再需要后用新迁移移除 |
| chunk_size/chunk_overlap、Embedding/Milvus配置 | 保留统一配置，不把部署参数散落在函数里 |

只收敛本轮尚未接入的P5代码，不重构已验收的P1～P4。未引用不等于可直接删，先检查实际调用和存储关联。

## 目录保持小而清楚

```text
backend/app/modules/rag/
    parser.py          # 解析入口及 TXT/Markdown 加载
    mineru_client.py   # 既有PDF适配
    schemas.py         # 既有解析数据及必要边界类型
    chunker.py         # 正文转Document并调用库切分
    embeddings.py      # 按配置创建百炼/Ollama集成对象
    vector_store.py    # 创建Milvus集成对象
    service.py         # 清晰的索引、检索流程
    exceptions.py      # 既有业务异常
```

这是目标目录，尚未创建的新文件不视为已有实现；不再给每个短函数单独建文件或抽象基类。

## 必须保留的项目规则

- metadata记录workspace_id、knowledge_base_id、document_id、version_id和来源位置；产品关联按需携带。无真实页码时不虚构。
- PostgreSQL保留成员权限、文档生效版本和发布状态的权威信息。Milvus过滤条件由服务端根据权限生成，不直接接受客户端过滤表达式；检索前限制范围，返回内容进入模型前再核实有效性。
- 不同Embedding模型/维度不能混用已有集合。记录Embedding与切分规则，配置变更后重建。
- 使用稳定片段编号，并验证集成库重复写入/upsert的实际行为；仅固定编号不等于已经实现幂等。
- 不在长事务里解析、调用模型或写向量库。结果未完成前不发布；部分写入失败要能重试或清理。
- 简化函数数量不意味着去掉文件路径检查、大小限制或租户隔离。

## 实施和验收顺序

1. 先只收敛chunker：真实LangChain切分，保留来源metadata，重写对应测试；不调用云端、不改数据库。
2. 核对引用与真实关联后清理重复P5类型/文件存储入口；保留已应用迁移，P4存储回归仍需通过。
3. 创建薄的Embedding工厂和Milvus工厂；先确认本机Milvus运行状态及依赖兼容性，不把旧部署文件当作服务已安装。
4. 一份测试文档完成写入、重试不重复和带空间过滤的检索；核对返回片段与来源。首次真实模型请求按项目既有授权和费用边界执行，不在普通测试里调用。
5. 正式索引使用现有Worker基础设施管理状态，避免每个算法步骤都新建独立队列；随后接发布和页面调用。

初期方案先做稠密向量语义检索。当前已由用户验证 Milvus BM25 与稠密向量的混合检索，以及子片段到 PostgreSQL 父正文的真实链路；完整索引 Worker 流程尚未完成。参考 [Milvus 混合检索集成](https://milvus.io/docs/full_text_search_with_langchain.md)，继续复用库，不手写倒排索引或融合算法。

## 2026-11-29 父章节切分修正（待用户保存核心代码）

- 现有问题：父片段复用一级到六级标题切分，短章节的“原因、处理步骤、注意事项”被拆成不同父正文。
- 本轮方案：普通切分仍默认识别一级到六级标题；父片段只按一级、二级标题分章，三级以下标题保留在正文内，超长章节继续按父长度限制拆分。
- 范围：按现有 ParsedBlock 分别处理，不跨块合并；这不是自动识别所有文档章节结构的通用方案。父标题层级当前作为切分规则传入，尚未增加环境变量。
- 验证脚本已更新：`backend/scripts/check_parent_child_chunks.py`，新增嵌套标题上下文、相邻章节隔离、代码围栏检查。
- 助手在内存中加载拟交付修改并运行该脚本，四组检查通过，无数据库或模型调用。核心文件未修改，用户保存后需再次运行脚本。
- 下一步仍为索引重试、检索候选过滤和完整任务流程；本轮不代表这几项已经完成。

### 后续：索引失败收尾（待用户保存）

- 已核对用户保存的父章节切分修改，与上轮交付一致。
- 提供 `processing.fail_index_job`：锁定当前索引轮次，检查版本处于 chunking/embedding，同一事务内将任务和版本改为 failed，保留解析正文及已有进度。
- 新增 `backend/scripts/check_index_failure.py`，模拟仓库检查业务分支；拟交付函数在内存中通过三组检查，不代表真实数据库锁、提交或并发验证。
- 核心函数尚未写入项目，亦未接入 Worker；本轮不代表页面失败状态已经联通。失败后重新排队、残留父片段与向量的清理仍待实现。

### 后续：索引重新排队（待用户保存、数据库验收）

- 已确认用户保存 `fail_index_job`。
- 本轮交付数据库重排步骤：条件更新失败轮次为 queued；仅重置未生效、未删除、已有解析正文的失败版本，并清理该版本父片段；两步同一事务，条件不符则回滚。
- 版本回到 parsing 是为了兼容当前 start_index_job 的入口条件，解析正文仍保留，不会调用解析器。attempt 在下次领取时递增。
- `requeue_index_job` 是内部事务函数，不是对外接口；后续 HTTP 入口必须检查管理员及空间权限，并在提交后投递索引消息。
- 已创建 `backend/scripts/check_index_retry.py`：真实数据库验证后外层事务回滚。仅检查脚本语法，等待用户保存核心函数后运行，未宣称数据库测试通过。
- Milvus 残留清理、旧 Worker 的迟到写入隔离与队列补投尚未实现；当前重排步骤不能单独视为可用的完整重试功能。

## 知识库现有代码重构（2026-11-29）

用户要求重构知识库后，直接调整现有模块，保持接口和已实现行为，不新增目录或通用框架。

| 文件 | 职责与本轮变化 |
|---|---|
| `backend/app/modules/knowledge/services/knowledge_base.py` | 知识库创建、列表、共享读取权限检查；权限函数从文档服务迁入 |
| `backend/app/modules/knowledge/services/document.py` | 上传、列表、预览、父正文检索编排；移除正文校验重复代码和 Milvus 参数细节 |
| `backend/app/modules/knowledge/services/processing.py` | 输入数据、解析主流程、短事务步骤、已有索引步骤；将主流程移到前面，索引读取复用正文校验 |
| `backend/app/modules/rag/parser.py` | 解析源文件，以及统一校验已保存的解析 JSON 和解析器版本 |
| `backend/app/modules/rag/vector_store.py` | 创建、写入和子片段混合检索；RRF 常量、范围条件、超时集中在这里 |

- 同步更新测试中的权限模拟位置，保留原来的权限、撤权、事务边界和文件验证断言。
- 新增统一本地回归入口 `uv run python -X utf8 -m scripts.check_knowledge_refactor`：34 项单元测试，加上父子切分、父正文检索、索引输入与失败分支检查。不连接外部服务。
- 本轮已通过上述本地检查；数据库重排脚本仍由用户运行。未运行真实数据库、Milvus、队列或付费云端测试。
- 已确认用户保存上一轮的索引重新排队函数。索引完整执行入口、队列接入、迟到写入保护和残留向量清理仍待开发；本轮重构不表示这些功能已经完成。
- 前文的 `rag/service.py` 是早期目标目录；当前不新增该文件，业务编排继续留在 knowledge 的现有服务中。

## 完整索引编排交付（待用户保存）

- 本轮一次提供 `run_index_job` 和 `complete_index_job`，复用领取、读取、父子切分、保存父正文、写向量、失败收尾的现有函数。核心代码仍由用户保存。
- `run_index_job` 接收已经创建的 Milvus 客户端，客户端由后续 Worker 按配置选择 Embedding 后创建。写向量在数据库事务外完成。
- 完成时重新读取数据库状态并校验任务轮次，将任务改为 succeeded、进度 100、版本改为 ready；不自动发布。
- 最终提交在处理失败的捕获范围之外，提交结果未知时不直接覆盖成 failed，也不贸然删除向量。
- 助手创建 `backend/scripts/check_index_runner.py`，对拟交付代码做内存加载后，11 项模拟检查通过。检查使用真实切分与现有入库封装，替换数据库和 Milvus 请求，不调用云端、不证明实际提交或队列成功。
- 尚未接入 Worker、自动建任务、发布、重试残留清理或模型配置隔离；不能将当前交付当作上传到检索的完整验收。

### 索引后台入口交付（待用户保存）

- 已确认用户保存 run_index_job 和 complete_index_job；实际保存代码通过 11 项本地模拟检查，已加入统一回归入口。
- 本轮提供 create_index_store、index_document_task、enqueue_index_job，分别放在现有 vector_store.py、tasks.py、dispatch.py，不新增业务文件。
- 客户端集合名由已有前缀加供应商、接口地址、模型和配置维度的摘要构成，同配置稳定，不同配置分开；后续检索必须复用这个工厂。摘要不包含密钥。实际向量维度验证、版本配置记录及旧集合迁移仍未实现。
- 新任务沿用现有默认队列；保存后 Worker 需重启加载任务。此时尚未自动创建、投递索引任务，也未增加超时恢复或自动发布。
- 新增 scripts.check_index_worker，对拟交付代码内存加载后，6 项模拟检查通过；不代表真实 Redis、Milvus 或模型调用成功。

### 解析到索引自动衔接（待用户保存、数据库验收）

- 已确认用户保存 index_document_task 与导入。
- 本轮交付：complete_parse_job 在现有事务中同时创建索引任务；新增 get_queued_index_job_id 查询成功解析任务对应的排队索引；parse_document_task 结束数据库事务后再投递。
- 保留解析主流程 bool 返回值。解析消息重复到达时可以重新查询、补发 queued 索引消息；正在运行或结束的索引任务不重复发送。队列错误向外传播，已提交的数据库任务仍保留，尚无定时索引补投。
- 更新 tests.check_parse_task：拟交付代码内存加载后 8 项模拟检查通过，覆盖事务内创建、事务外发送、失败传播及重复消息。
- 更新 tests.check_parse_processing：新增自动创建索引、查询范围和创建失败时解析状态/正文关联回滚检查。真实数据库测试待用户运行，未调用实际消息队列、Milvus 或模型。

### 保存位置与重复定义修复

- 用户数据库检查在 get_queued_index_job_id 报 AttributeError；检查发现函数误放 services/job.py，已将原函数移到 repositories/job.py。
- processing.py 的 complete_parse_job、tasks.py 的 parse_document_task 各存在新旧两份，已在原位置保留新实现并移除重复定义。
- 实际保存代码通过 tests.check_parse_task 的 8 项模拟检查；知识库顶层函数和类重复扫描通过。真实数据库事务检查仍待用户重新运行。

### 索引完成后发布（待用户保存）

- 用户反馈解析事务检查通过，继续交付自动发布。
- publish_document_version 增加 expected_status，默认仍为 ready；索引完成入口在向量写入成功后明确传 embedding，复用文档→版本的加锁顺序，不提前更新版本行。
- complete_index_job 同一事务内发布版本、切换 active_version_id、将索引任务改为 succeeded。自动流程从 embedding 直接到 published，ready 保留给已有准备完成后独立发布的路径。
- 更新 scripts.check_index_runner：拟交付完成函数内存加载后 11 项模拟检查通过。更新 check_parent_chunk_storage 的 --complete-index 检查：提交前失败回滚、保留旧生效版本、发布成功后父正文可读；真实数据库验证待用户运行。
- 本轮未修改核心函数；用户应替换原定义，不追加同名函数。此变更不包含旧向量清理、候选过滤优化或索引超时恢复。

### 检索前有效版本过滤（待用户保存、数据库验收）

- 已核对用户保存自动发布函数，并对实际代码运行 scripts.check_index_runner，11 项通过；不据此推断真实发布数据库检查已经通过。
- 本轮提供 list_active_version_ids、替换 search_document_chunks 和 search_parent_chunks。版本列表来自 PostgreSQL：本空间、本知识库、未删除文档、active_version_id 对应的 published 版本。
- Milvus 子检索使用 version_id in 列表条件，在选取 top_k 前排除历史和未发布版本；没有有效版本时不调用向量服务。返回父正文前的权限、版本复查继续保留，处理检索期间撤权/版本切换。
- top_k 仍表示子片段候选数；父正文去重后数量可能更少，本轮不修改这个含义。有效版本非常多时的大型过滤表达式优化后置，当前列表不截断。
- 更新 check_parent_search：拟交付函数内存加载后 7 组模拟检查通过，涵盖旧版本先排名、空有效版本列表、无权限、撤权与空问题。
- check_parent_chunk_storage --retrieval 已补有效版本 SQL 列表检查：历史 published 版本、未发布、已删除、跨范围均排除。真实数据库与 Milvus 测试由用户运行；核心文件未代写。

### 完整基础链路验收脚本

- 用户已保存版本过滤函数，但 vector_store.search_document_chunks 的范围字符串引号有误，version_id 条件被拼进 knowledge_base_id 的字符串。实际运行 check_parent_search 已复现；提供原 scope 行替换为两行的纠正，核心文件仍待用户保存。
- 内存中纠正上述两行后，7 组父正文检索模拟检查通过；不据此标记用户磁盘文件已修复。
- 新增 scripts.check_knowledge_pipeline：真实 PostgreSQL 保存点和临时目录，执行保存源文件→真实 Markdown 解析→自动创建索引任务→run_index_job→自动发布→检索父正文；验证重复执行跳过、历史版本过滤和正文上下文。
- 默认模式替换向量库调用，不访问模型或 Milvus；--live 按配置调用真实向量模型，使用随机 test_knowledge_pipeline_* 集合，结束时删除该集合。两种模式均回滚测试数据库记录、清理临时文件，不接触已有文档或生产向量集合。
- 脚本已通过 Ruff、语法及 --help 入口检查；尚未执行数据库或真实模型验收，由用户运行。不覆盖真实 HTTP 上传、消息发送/消费、PDF 解析和并发故障恢复。
