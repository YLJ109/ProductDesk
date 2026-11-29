# 已过期接续点，仅供追溯

## 当前接续点（优先读取）

- 最新核对：用户已保存完整Markdown切分入口，重复sources及递归调用已移除，长度/重叠为必填。助手仅同步check_chunker测试并补Markdown标题、长章节、空白、非法格式检查，13项通过、Ruff通过。以下“当前待修复”描述属于此前快照。用户要求继续写代码推进P5，不能连续只讲概念。下一学习步骤为用户新建rag/embeddings.py，利用langchain-openai兼容客户端按配置连接百炼/Ollama；目前仅提供代码，依赖尚未安装、文件尚未保存、未调用模型。

2026-11-29 按用户“优化记忆、准确开发”要求重新核对；当前核心源码由用户手写，助手只检查、解释与提供位置明确的代码。没有新的明确代写授权，不直接改业务源码。示例调用必须标明“函数外示例，不粘贴到函数体”；替换段必须给出明确起止，检查当前保存内容后再推进。

- P1～P4：已完成当前范围本机功能验收；本轮仅做有限简化，详见p1-p4-simplification-plan.md，不代表生产审计完成。
- P5当前待修复：chunker.py仍含两段sources构造，以及函数内部两次split_document自调用。用户最新明确质疑的是两个chunks赋值示例；它们是两种格式的独立示例，应全部从函数内部删除，仅保留splitter.split_documents(sources)。不是要给chunks换两个名字。
- 配置：.env/.env.example已有PRODUCTDESK_CHUNK_SIZE/CHUNK_OVERLAP，Settings已校验；函数仍有1000/150默认值，且没有实际业务调用方传入Settings。建议参数改必填，由后续索引业务统一读取Settings传入。分隔符暂属切分算法规则，不必把所有常量塞进.env。
- Markdown：用户已保存标题切分代码，但仍被前面的递归阻断。add_start_index注释须改为输入章节内位置，不能说原文件绝对位置。PDF已通过MinerU获得Markdown；TXT与MD的切分策略应明确区分。
- 当前测试：在backend目录执行check_chunker，10个测试产生14条错误（含子测试），均因调用缺少content_format；原10项通过仅适用于旧版本。测试需同步参数、section_index和Markdown场景。未运行云端。
- 已清理：用户停止代写指令到达前，移除未调用的切分文件读写、专属上限配置/测试、attach_chunked_content/mark_document_chunking；parsed存储保留并简化。清理时只读数据库/文件核对关联数、切分中版本、切分文件均为0；当时23项本地测试与17项存储断言通过，不覆盖当前用户改动后的切分代码。已应用迁移及兼容列保留。
- Embedding、Milvus索引、过滤检索、引用回答尚未接入。技术方向：LangChain、MinerU、Milvus，Embedding支持用户指定的百炼/Ollama；运行状态接入时核实。
- 下一步只修复并验收当前切分入口，不继续新增包装层或提前推进向量索引；遵守用户手写核心逻辑的边界。未提交Git。

旧接续记录已移至[历史记录](history/development-handoff-before-2026-11-29-rag-review.md)，仅供追溯，不作为下一步指令。
