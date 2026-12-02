# P1—P6 代码重构结果

日期：2026-11-30。用户本次明确授权“直接修改项目文件，完成后说明改动”，替代本次任务中的后端手写分工。没有提交/推送Git，没有重建数据库或清空用户文档和向量。

## 实际修改

| 阶段 | 主要文件（backend/app/起） | 改动 |
| --- | --- | --- |
| P1 产品 | modules/products/services/product.py、repositories/product.py、api/products.py | 新增/编辑共用SKU约束冲突处理；列表与总数共用过滤；保持版本更新和空间隔离。 |
| P2 认证 | common/web/dependencies.py、exception_handlers.py及业务路由 | 集中CurrentUserDep，复用恒定时间CSRF比较；HTTP错误含义不再依赖Python函数名称；保留Cookie/Redis会话。 |
| P3 空间 | modules/workspaces/services/workspace.py、invitation.py及api | 统一锁定有效空间入口；成员管理和创建邀请共用，保留所有者保护与锁顺序。 |
| P4 任务 | jobs/maintenance.py、modules/knowledge/repositories/job.py、services/processing.py、tasks.py | 解析/索引共用维护编排；新增索引自动补投、超时收尾和执行轮次保护。旧运维入口与Celery任务名称保留兼容。 |
| P5 RAG | 新增modules/knowledge/services/retrieval.py；修改document.py、rag/chunker.py、vector_store.py及调用方 | 检索从上传/预览服务拆出；共用来源编号、预算与格式；统一切片配置；同版本父编号稳定，向量重试upsert；预过滤有效父编号以排除孤儿向量。 |
| P6 Agent | modules/agent/service.py、tools.py、conversations/streaming.py及相关路由 | create_agent取代两套手写执行循环；官方中间件限制调用；同步/流式共用定义；artifact传递来源和草稿；同轮重复草稿调用只保存一次。 |

并行来源合并使用锁保护预算，输出来源快照不倒退。写草稿必须单独调用，不能与读工具同批并行。现有对话幂等、停止保留、来源复核、历史恢复及正式建单确认/唯一约束保留。

应用代码统一Ruff导入检查和120列格式；格式化不算新增业务功能。模型注册的副作用导入明确保留，包括Ticket。前端API与SSE契约兼容，本轮没有改Vue外观。

## 依赖与配置

新增并锁定langchain 1.5.2、langgraph 1.2.24；uv.lock已更新。本项目实际PyMilvus为3.0.3，之前隔离环境的3.0.4不是项目安装结果。

配置默认值与.env.example补充：

```dotenv
INDEX_JOB_TIMEOUT_SECONDS=3600
AGENT_MODEL_CALL_LIMIT=4
AGENT_TOOL_CALL_LIMIT=6
```

真实.env未修改，默认值可直接使用。索引时限为最大执行时长，不意味着强制中止远程请求或线程；迟到结果由任务轮次与检索范围隔离。

没有新增数据库字段或迁移；只读确认当前数据库为d73f902a68bc（head），未执行upgrade/downgrade。

## 已执行验收

- 247项离线行为测试通过，使用真实LangChain图与模拟模型/工具，覆盖任务、检索、来源、限额、草稿、消息历史与流式收尾。
- 12组真实依赖回归通过：产品空间隔离、产品验收、认证、空间服务/权限/角色/移除、邀请接受/服务/发送失败、解析超时，以及知识库流水线。测试SQL回滚、Redis测试数据清理；邮件和流水线向量出口模拟。
- 新增真实SQL恢复检查通过：索引补投、过期收尾、新轮次重试、迟到完成/失败拒绝；队列出口模拟，数据全部回滚。
- 独立Milvus测试集合使用本地固定假向量，通过首次写入与重复upsert仅一条主键记录验证；集合已清理，未调用云端Embedding。
- 47个HTTP操作和55个模型的接口结构基线一致。
- 前端pnpm build通过。本轮未重新做浏览器/安卓真机验收。

日志：backend/runtime/refactor-20261130/final-regression.log。初始initial-tracked.diff只保存跟踪文件差异，不是未跟踪文件和外部数据的完整备份。

## 可复制检查命令

在backend目录执行：

```powershell
uv run python -X utf8 -m scripts.check_refactor_contract
uv run python -X utf8 -m scripts.check_p1_p6_refactor
uv run python -X utf8 -m scripts.check_p1_p6_refactor --database
uv run python -X utf8 -m scripts.check_document_recovery --database --live
```

默认检查不调用外部服务；--database使用真实SQL/Redis并回滚/清理；--live额外使用独立Milvus集合和假向量。

## 尚未完成的验收

真实Worker进程中断/Redis断网演练、新Agent真实百炼/Ollama工具链、真实并发建单和安卓键盘未在本轮验证。孤儿向量被过滤隔离，不物理删除用户历史向量；大知识库下父编号过滤表达式须压测，必要时改用索引代次过滤。生产高可用不在本轮交付范围。

本轮重构的是P1—P6已有主链路，不能据此宣称P7—P9已实现或生产验收全部完成。已运行的API、Worker和Beat需正常停止后重启，才能加载新代码；未擅自停止用户进程。
