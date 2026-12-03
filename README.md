# ProductDesk

基于 RAG 与智能体的企业产品知识问答与售后工单协同平台。

ProductDesk 将产品资料、知识检索和售后处理整合到统一工作台，为客服、技术支持和资料管理员提供带来源的知识问答与人工确认的工单流程。

[快速开始](#快速开始) · [部署指南](deploy/app/README.md) · [架构文档](docs/architecture.md) · [运维手册](docs/operations-runbook.md)

## 核心能力

- **产品与知识管理**：按工作空间管理产品、知识库和文档，支持文档版本、解析预览、异步索引与发布。
- **可追溯的知识问答**：父子切分、语义向量与 BM25 混合检索，通过 RRF 融合排名；知识回答展示经来源匹配核验的原文摘录和引用。
- **智能体协同**：按意图路由至产品查询、知识检索或售后申请，使用限定业务范围的工具完成任务。
- **人工确认工单**：助手保存草稿，用户确认后创建正式工单；支持持久化暂停与恢复、版本校验和幂等确认。
- **空间与权限隔离**：空间所有者、管理员和成员角色，知识库可见范围及邀请管理；平台身份与空间角色独立。
- **运行管理**：模型配置、空间用量、审计日志、调用预算、执行超时、健康检查及备份恢复工具。

## 产品预览

![ProductDesk 售后助手工作台](docs/assets/delivery/chat-1440.png)

[查看移动端界面](docs/assets/delivery/chat-390.png)。截图使用隔离环境中的演示资料。

## 系统架构

采用模块化单体后端，在线请求与文档后台任务分别执行。

```mermaid
flowchart LR
    Browser[Vue 工作台] --> Gateway[Caddy]
    Gateway --> API[FastAPI]
    API --> SQL[(PostgreSQL)]
    API --> Redis[(Redis)]
    Redis --> Worker[Celery Worker]
    Beat[Celery Beat] --> Redis
    Worker --> Files[文件存储]
    API --> Files
    Worker --> Milvus[(Milvus)]
    API --> Milvus
    API --> Models[对话与向量模型]
    Worker --> Models
```

| 组件 | 技术 | 职责 |
|---|---|---|
| 工作台 | Vue 3、TypeScript、Vite | 产品、知识、对话、工单与管理界面 |
| API | Python、FastAPI、SQLAlchemy | 认证授权、业务事务、检索与 SSE 事件 |
| 智能体 | LangChain、LangGraph | 意图路由、工具调用与持久审批 |
| 业务存储 | PostgreSQL | 业务记录、文档父正文、版本与检查点 |
| 检索 | Milvus | 子片段向量及关键词索引 |
| 异步处理 | Redis、Celery | 会话、任务队列、文档处理与维护任务 |
| 入口 | Caddy | 静态资源、同源代理与 TLS |

知识回答在核验完成后发送正文；产品查询与闲聊支持增量输出。文档处理在解析、索引完成后发布有效版本，查询与引用读取均检查权限和版本状态。详细模块边界见 [架构说明](docs/architecture.md)。

## 快速开始

### 环境要求

| 依赖 | 要求 |
|---|---|
| Python | 3.12+，使用 uv 管理依赖 |
| Node.js | 24，pnpm 10.11.0 |
| 数据库与队列 | PostgreSQL 16、Redis |
| 知识检索 | Milvus 与可用的向量模型服务 |
| 对话模型 | 云端模型服务或 Ollama |
| 文档与邮件 | PDF 解析配置 MinerU；验证码与邀请投递配置 SMTP |

### 后端

以下命令使用 PowerShell，从仓库根目录执行。先准备数据库、Redis 及所需外部服务。

```powershell
cd backend
uv sync --locked
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

根据 [配置模板](backend/.env.example) 填写连接信息、认证密钥和外部服务凭据，再初始化并启动：

```powershell
uv run alembic upgrade head
uv run python -m scripts.setup_agent_checkpoints
uv run python -m app.main
```

在三个独立终端中进入 `backend`，分别启动普通 Worker、维护 Worker 和单实例调度器：

```powershell
uv run python -m app.jobs.worker
```

```powershell
uv run python -m app.jobs.worker --maintenance
```

```powershell
uv run celery -A app.jobs.celery_app:celery_app beat --loglevel=INFO
```

### 前端

在新终端中从仓库根目录执行：

```powershell
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

前端默认地址为 `http://localhost:5173`，具体以终端输出为准；API 文档位于 `http://127.0.0.1:8000/docs`。平台管理员初始化与管理范围见 [平台模块说明](docs/platform-module-layout.md)。

## 部署与运维

提供 Linux 容器镜像及 Docker Compose 编排，包括 Web、API、文档 Worker、维护 Worker、单实例 Beat、数据库、Redis 和单次迁移任务。Milvus、模型、解析及邮件服务按部署环境配置。

- [容器部署](deploy/app/README.md)：环境配置、构建、服务编排、反向代理与 HTTPS。
- [运维手册](docs/operations-runbook.md)：发布、备份、恢复与回滚流程。
- [Milvus 配置](deploy/milvus/compose.yaml)：向量检索服务编排。

备份需覆盖数据库和文件存储，并单独保管解密所需密钥。恢复后重建向量索引并验证检索，再开放知识问答。就绪检查覆盖 PostgreSQL 和 Redis，外部模型及解析服务需独立探测。

## 测试与评测

在 `backend` 目录执行：

```powershell
# 离线测试：默认不读取本机 .env，不调用真实模型
uv run pytest -q

# 后端检查、前端格式与类型、构建及离线测试
uv run python -X utf8 -m scripts.check_code_quality

# 集成测试：需准备 PostgreSQL 和 Redis，使用随机 schema 隔离
uv run pytest tests/integration --integration -q
```

[CI 工作流](.github/workflows/ci.yml) 分别执行离线检查和数据库集成测试。真实模型评测、检索指标和恢复演练按独立流程执行：

- [测试指南](backend/tests/README.md)
- [检索与模型评测](backend/evals/README.md)

来源核验验证摘录与检索输入的归属关系，资料质量和业务适用性仍需维护者审核。模型质量与容量应基于实际数据、服务配置和负载评估。

## 项目结构

```text
backend/
  app/
    core/           配置与公共基础能力
    modules/        认证、空间、产品、知识、对话、智能体、工单等业务模块
    jobs/           后台任务与调度入口
  scripts/          管理、验证与运维脚本
  tests/            自动化测试
  evals/            检索与模型评测
frontend/           Web 工作台
deploy/             容器构建与服务编排
docs/               架构、部署与运维文档
```

## 安全与数据管理

- 认证、空间隔离、知识库可见范围及工单操作由服务端校验；知晓资源编号不代表具有访问权限。
- 智能体仅生成售后草稿；正式建单必须经过用户确认，确认时重新检查权限、草稿状态、产品和参考资料。
- `.env`、凭据、上传资料和业务备份不得提交至版本库；日志与问题反馈中应移除敏感信息。
- 生产环境使用 HTTPS 和受限网络，数据库、Redis 与 Milvus 不直接暴露公网；密钥、备份和访问权限按部署环境管理。
