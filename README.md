# ProductDesk

企业产品知识问答与售后工单协同平台，面向客服、售后、技术支持与资料管理员。

在有权限的空间内维护产品与资料，完成上传、解析、索引和带引用问答；智能助手查询产品和知识，保存售后草稿，由用户明确确认后生成工单。审批可持久恢复，重复确认不重复建单。

## 架构与核心能力

```mermaid
flowchart LR
    UI[Vue 工作台] --> Proxy[Caddy 同源代理 / SSE]
    Proxy --> API[FastAPI 模块化单体]
    API --> SQL[(PostgreSQL / 业务与检查点)]
    API --> Redis[(Redis / 会话与队列)]
    Redis --> Worker[Celery 解析与索引 Worker]
    Beat[单实例 Beat] --> Maintenance[维护 Worker]
    Worker --> Files[原始与解析文件]
    Worker --> Search[Milvus dense + BM25 / RRF]
    API --> Graph[LangGraph 路由与工具循环]
    Graph --> Search
    Graph --> Model[云端模型 / Ollama]
```

- **多租户与权限**：空间角色、邀请、成员管理；平台身份与空间身份独立，查询、引用和审批均由服务端校验。
- **资料与 RAG**：版本化上传、任务心跳与失败恢复、MinerU PDF 解析、父子切分、中文混合检索；生成后复核引用权限与生效版本。
- **对话与助手**：知识问答、产品/知识/售后路由、SSE 事件、停止与历史；知识正文核验后发送摘录，产品与闲聊保持增量输出。调用次数和总时长有预算，供应商未知 token 不计为零。
- **人工审批**：LangGraph interrupt/resume、PostgreSQL 检查点；固定草稿参数、乐观版本、幂等确认及同事务审计。
- **管理与运维**：账号启停、平台元数据、模型配置加密、空间用量与审计、健康检查、Linux Compose、停写备份与空目标恢复。

目录与边界见 [架构说明](docs/architecture.md)，部署演进见 [P8 进度](docs/p8-learning-progress.md)，最新本地开发与实验结论见 [P9 收尾](docs/p9-closeout.md)。历史文档保留当时证据，不能将历史部署结果当作当前工作区版本已上线的证明。

## 从零了解项目

按业务、架构、数据、检索、智能体与工程交付六部分阅读；每部分配有 AI 教学图。图片用于解释概念，不作为实现或效果验收证据。

| 部分 | 内容 | 教学图 |
|---|---|---|
| 1 | 产品与业务全景：资料、问答与售后协同 | [业务全景](docs/assets/project-guide/learning-01-overview.png) |
| 2 | 系统架构：前端、后端、存储、队列与模型分工 | [架构与分工](docs/assets/project-guide/learning-02-architecture.png) |
| 3 | 数据与权限：成员关系、知识库范围与服务端校验 | [数据与权限](docs/assets/project-guide/learning-03-data-permissions.png) |
| 4 | RAG：文档处理、混合检索与原文摘录核验 | [知识问答链路](docs/assets/project-guide/learning-04-rag.png) |
| 5 | 智能体：受限工具、草稿、人工确认与幂等建单 | [智能体与售后](docs/assets/project-guide/learning-05-agent.png) |
| 6 | 工程交付：测试、评测、恢复与项目表达 | [交付与证据](docs/assets/project-guide/learning-06-delivery.png) |

学习目标、源码定位与接续记录见 [学习系列](docs/project-learning-series.md)。知识回答采用核验后的原文摘录；售后草稿仍需人工检查，正式工单创建不等于维修完成。

## 启动

需要 Python 3.12+、uv、Node.js 24、pnpm 10.11.0、PostgreSQL 16、Redis。完整问答另需 Milvus、向量模型和对话模型；PDF 解析需 MinerU，验证码与邀请投递需 SMTP。缺少外部依赖不代表完整链路可用。

以下路径从仓库根目录开始：

```powershell
cd backend
uv sync --locked
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 按模板填写数据库、认证密钥、SMTP 和外部服务；已有 .env 不覆盖。
uv run alembic upgrade head
uv run python -m scripts.setup_agent_checkpoints
uv run python -m app.main
```

分别在新终端启动：

```powershell
# backend 目录：普通 Worker、维护 Worker、唯一 Beat 各占一个终端
uv run python -m app.jobs.worker
uv run python -m app.jobs.worker --maintenance
uv run celery -A app.jobs.celery_app:celery_app beat --loglevel=INFO

# frontend 目录
pnpm install --frozen-lockfile
pnpm dev
```

浏览器访问前端终端打印的地址（通常为 http://localhost:5173），API 文档为 http://127.0.0.1:8000/docs。Windows Worker 使用项目开发入口；部署采用 Linux prefork。平台管理员初始化见 [平台模块说明](docs/platform-module-layout.md)。

容器部署采用 8 个 Compose 服务定义（包含单次 migrate，常驻 7 个），Milvus 为外部服务。配置与操作见 [部署指南](deploy/app/README.md)，备份、发布及恢复见 [恢复手册](docs/operations-runbook.md)。这不是一个无需配置即可上线的公共演示站。

## 验证

```powershell
# backend 目录：默认离线，不读取本机 .env 或调用真实模型
uv run pytest -q
# Ruff、格式、前端类型/构建及 pytest
uv run python -X utf8 -m scripts.check_code_quality
# 显式连接本机 PostgreSQL/Redis；写入只在随机 schema，最终清理
uv run pytest tests/integration --integration -q
# Docker：新建两套临时环境执行备份恢复演练
uv run python -X utf8 -m scripts.check_backup_restore
```

[GitHub Actions](.github/workflows/ci.yml) 分开执行离线质量检查与 PostgreSQL/Redis 集成测试，不向 PR 提供供应商密钥。配置已入库不代表远程 CI 已执行通过；最近本地结果及限制见 [P9 收尾](docs/p9-closeout.md)。其他真实模型与浏览器专项见 [测试指南](backend/tests/README.md)。

## 证据与边界

- P1～P6 业务主链路、P7 持久审批已有分层验收记录；本轮真实模型产品查询→检索→草稿→确认与幂等再次通过。单次通过不等于供应商及网络长期稳定。
- 备份演练包含实际迁移后的 PostgreSQL、检查点及文件；Milvus 采用恢复片段后重建索引，必须另外验收检索才能开放问答。
- P8 各项实际结果及剩余外部验收以进度表为准；单机 Compose 不承诺高可用、SLA 或生产容量。
- P9本地四项优化与回答依据保护已收尾：固定评测、检索对照、聊天状态、预算估价、流式文件恢复及当前全部父正文向量重建。[收尾与限制](docs/p9-closeout.md)保留失败、保守拒答与证据范围；不宣称生产准确率或稳定容量。
- 最终固定评测集为90题；最终真实回答抽样为6个请求，5份核验摘录、1次保守拒绝，不代表90题全部答对。摘录匹配验证来源归属，不证明原资料正确或现实操作适用。
- 当前资料快照恢复核对包含42份文档、144个父片段、84个文件及476个子片段索引；SQL/文件恢复15.871秒，向量重建另141.108秒，不将前段耗时当作完整恢复时间。
- 最新本地改动未在该收尾批次更新虚拟机或重启既有应用进程；生产发布、持续负载和独立人工复核不在已完成承诺内。
- `.env`、上传数据、测试输出和本机交接快照不纳入 Git。备份含业务数据与加密配置，密钥须另行安全保管。

## 实际页面

以下为本轮隔离环境、演练资料、真实模型执行后的截图（非真实客户资料）：

![桌面售后助手](docs/assets/delivery/chat-1440.png)

[查看手机页面](docs/assets/delivery/chat-390.png)

P8交付验证包含HTTPS真实业务及小样本向量恢复。P9最终本地验证：416项pytest＋79个子测试、7项真实集成（独立临时Redis）、九组状态及审批浏览器模拟回归；真实模型与当前资料恢复结果见P9记录，不能将不同范围的证据合并为生产验收。

## Agent 与评测

[Agent详细介绍图](docs/assets/project-guide/04-agent-detail.png)说明工作流、工具循环、RAG及人工审批。[评测运行与预算说明](backend/evals/README.md)给出复现命令和指标边界。
