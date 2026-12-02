# Agent 与 RAG 重写方案

> 实施状态更新：已获直接修改授权，Agent官方执行器、共享RAG检索、结构化来源和索引幂等已落地，见 [重构结果](p1-p6-refactor-results.md)。以下“业务未替换”属于早期状态，当前以结果记录为准。

> 2026-11-30 范围扩大：P1—P6 全项目重构以 [统一计划](p1-p9-rewrite-plan.md) 为总入口。本文保留 Agent/RAG 专项约束，不再单独决定全项目实施顺序。

决策日期：2026-11-30。状态：方案确定，业务代码尚未替换，依赖兼容尚未验收。

用户要求：重写 Agent 与 RAG，参考截至 2026 年 11 月可核实的官方维护方案；能用库就用库，保持简单。后端业务核心由用户编写，助手提供完整替换代码、测试脚本和文档；Vue 由助手维护。

## 选型与边界

- Agent 使用 LangChain 当前稳定 API `create_agent`，底层交给 LangGraph 执行。取消手写模型/工具循环及同步、流式两套循环。执行次数使用官方 middleware（中间件）限制，具体参数以最终锁定版本验证。
- 知识库问答使用两阶段 RAG：先检索，再回答。智能助手按需调用同一个检索工具。二者共享检索、来源编号和正文预算，不再分别实现。
- PDF 经 MinerU 生成 Markdown；TXT、Markdown 使用现有文本读取。使用官方 Markdown 标题切片器与递归切片器，不自行实现切片算法。
- Milvus 使用服务端 BM25 与稠密向量混合检索、RRF 排名融合。父正文仍存 PostgreSQL，子片段存 Milvus。保留生效版本、软删除和权限过滤。
- 模型继续使用用户选择的百炼和 Ollama；配置集中于 Settings/.env，不更换供应商或自动调用付费服务。
- 模型重排作为后续效果实验：只有固定问题集显示质量收益且耗时可接受才接入。RRF 排名融合不等同于模型重排。
- 既有对话数据库继续负责用户可见历史。首轮重写不引入第二套持久历史；若以后使用 checkpointer（执行状态检查点），必须明确状态归属、用户隔离、恢复和清理规则。

## 接口与行为

2026-11-30 第一批 RAG 教学代码：提供 answer.py 完整替换版，新增 create_chat_model 统一供应商选择，复用空资料答复；保留两个供应商工厂、普通/流式回答及超时回退改写入口。候选实现仅在独立进程内存执行，13 项既有模拟检查通过，业务文件未替用户保存。尚未修改切片、检索、索引或 Agent，不能视为重写完成。

保持现有对话 HTTP 接口及 SSE 事件 started、existing、delta、sources、draft、done、error；前端无需因重写改变消息协议。

保留请求幂等、历史加载、停止保留部分回答、来源失效检查、草稿确认/取消和唯一建单约束。模型只生成草稿，正式建单仍经用户确认。身份和空间来自鉴权上下文，不交给模型指定。

同步旧接口如保留，应复用同一 Agent 定义；不得再次复制工具执行循环。每个草稿工具的重复执行策略必须验证，不能因框架更换默认认为无副作用。

## 实施顺序

2026-11-30 隔离环境基线：langchain 1.5.2、langgraph 1.2.24、langchain-core 1.8.5、langchain-openai 1.8.5、langchain-milvus 0.4.0、pymilvus 3.0.4。check_rewrite_dependencies.py 已验证模拟工具循环、content_and_artifact 结构化来源及 updates 步骤流。没有安装到项目环境；尚未验证全部项目依赖联合解析及真实模型 token 流。启用 middleware 后末尾事件不保证是 model 节点，消费者必须按节点/事件类型识别。

1. 兼容基线：核对 LangChain、LangGraph、Milvus 集成、PyMilvus 和模型客户端的发行版本及本地接口，在隔离环境解析依赖后锁定版本。compose 声明 Milvus v3.0.5，不代表已运行该版本，需查询服务确认。保留现有数据及提交差异，不执行清空或升级数据库。
2. 重写 RAG：统一模型创建入口、切片配置、检索与来源处理；保持索引产物字段及父子编号契约。如实际需要改变切片或集合结构，应先新建测试集合并重建测试文档索引，不能直接复用不兼容旧数据。
3. 重写 Agent：统一 create_agent 定义、工具返回及流式适配；来源和草稿走结构化结果，避免自行 JSON 往返和按工具名称堆执行分支。工具节点可能并行执行，编号及预算不得依赖无保护的共享可变列表。
4. 接入及验收：接回对话服务，分别验证知识库和智能助手；通过后再移除未引用的旧实现、更新原测试，不删除历史迁移或用户数据。

## 验收

- 离线：普通回答、工具调用、无结果、模型/工具上限、异常、来源去重与预算、停止保留、重复请求不重复生成。
- 检索：中文语义问题、精确型号关键词、父子关联、跨空间拒绝、删除及旧版本排除。对比调整前后命中情况。
- 真实链路：TXT、Markdown、PDF 各一份，上传→解析→索引→发布→检索→带来源流式回答。
- 售后：草稿保存一次、确认及重复确认同一单、取消/过期/撤权拒绝；不能因 Agent 自动重试而重复产生草稿。
- 页面：两种模式历史恢复、切换保留、停止后再发、移动端输入与滚动。

模拟检查、真实数据库检查、真实模型检查分别报告，不互相替代。

## 官方与开源参考

- Agent：https://docs.langchain.com/oss/python/langchain/agents
- 流式：https://docs.langchain.com/oss/python/langchain/streaming
- 限制中间件：https://docs.langchain.com/oss/python/langchain/middleware/built-in
- 检索架构：https://docs.langchain.com/oss/python/langchain/retrieval
- Markdown 切片：https://docs.langchain.com/oss/python/integrations/splitters/markdown_header_metadata_splitter
- Milvus 集成：https://docs.langchain.com/oss/python/integrations/vectorstores/milvus
- Milvus 模型重排：https://milvus.io/docs/v2.6.x/model-ranker-overview.md
- Dify 父子索引：https://github.com/langgenius/dify/blob/main/api/core/rag/index_processor/processor/parent_child_index_processor.py

官方在线文档可能领先于已安装版本。本文不声称某个方案客观最先进；实施时按已验证的稳定接口和项目需求选择。
