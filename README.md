# ProductDesk

**企业产品知识问答与售后工单协同平台**

ProductDesk 面向客服、售后、技术支持与资料管理员，将产品资料、知识检索、智能助手和工单处理放在同一工作空间。回答关联可追溯来源，售后申请经过人工确认后进入正式工单流程。

[快速开始](#快速开始) · [系统架构](#系统架构) · [部署运维](#部署与运维) · [开发验证](#开发与验证) · [文档索引](#文档索引)

> 当前提供可运行的开发与试点实现。自动化检查、隔离集成和恢复演练已有记录；生产容量、独立业务评测、企业 SLA 与生产运维验收需在目标环境完成。当前交付状态见 [项目说明](docs/project.md)。

## 核心能力

| 能力             | 当前实现                                                                                                            |
| ---------------- | ------------------------------------------------------------------------------------------------------------------- |
| 产品与资料管理   | 工作空间内管理产品、知识库、文档版本；异步解析、预览、索引和发布                                                    |
| 带来源的知识问答 | 父子片段检索、向量与 BM25 混合召回、RRF 排名融合；知识回答核验摘录与来源归属后展示                                  |
| 智能助手         | 产品查询、知识检索与售后申请协同；工具范围受业务权限约束                                                            |
| 人工确认工单     | 草稿持久化、确认与恢复、版本冲突保护及幂等建单；正式工单支持负责人、状态、处理记录、客户/受理编号、优先级和到期时间 |
| 多空间协作       | 所有者、管理员、成员角色；知识库可见范围、成员与邀请管理；平台管理员与空间角色独立                                  |
| 管理与观测       | 模型配置、空间用量、操作审计、生成并发与轮次限制、健康检查、只读监控及备份恢复工具                                  |

## 产品预览

![ProductDesk 售后助手工作台](docs/assets/delivery/chat-1440.png)

[移动端预览](docs/assets/delivery/chat-390.png)。截图来自隔离环境中的演示资料；界面可能随版本更新。

## 系统架构

采用模块化单体：API 承担在线业务，文档处理与维护任务由独立 Worker 执行，PostgreSQL 保存业务事实与审批检查点。

```mermaid
flowchart LR
    Browser[Vue 工作台] --> Gateway[Nginx]
    Gateway --> API[FastAPI]
    API --> SQL[(PostgreSQL)]
    API --> Redis[(Redis)]
    Beat[Celery Beat] --> Redis
    Redis --> Worker[文档与维护 Worker]
    API --> Files[文件存储]
    Worker --> Files
    API --> Milvus[(Milvus)]
    Worker --> Milvus
    API --> Models[对话与向量模型]
    Worker --> Models
```

| 层级     | 技术与职责                                                          |
| -------- | ------------------------------------------------------------------- |
| Web      | Vue 3、TypeScript、Vite；产品、资料、对话、工单与管理界面           |
| API      | Python、FastAPI、SQLAlchemy、Pydantic；认证授权、输入输出契约与事务 |
| 智能体   | LangChain、LangGraph；意图路由、受限工具调用与持久化审批            |
| 数据     | PostgreSQL；业务记录、文档父正文、版本、审计和检查点                |
| 检索     | Milvus；子片段向量与关键词索引，混合检索与排名融合                  |
| 异步处理 | Celery、Redis；任务投递、会话、文档处理与周期维护                   |
| 服务入口 | Nginx；静态资源、同源代理、流式转发与 TLS                           |

### 关键业务边界

- **授权与版本**：检索前检查范围，检索后回查当前权限与有效版本；生成完成后再次复核，核验通过再发送知识正文、来源及草稿。来源归属核验不等同于资料真实性或业务正确性认证。
- **人工确认**：智能助手生成草稿；正式建单重新检查操作人权限、草稿状态、版本、产品和参考资料，避免重复确认或过期授权生效。
- **事务一致性**：业务状态与相应处理记录、审计共同提交；版本号用于防止并发覆盖。工单活动使用时间与编号组成稳定分页游标。
- **调用治理**：单轮预算与执行截止时间之外，生成入口限制用户/空间并发、分钟请求和空间每日轮次；超额返回 `429`，限额依赖不可用返回 `503`。轮次限额不代表费用额度。

详细设计见 [架构说明](docs/architecture.md)、[平台模块](docs/configuration.md) 与 [提示词维护](docs/configuration.md)。

## 快速开始

### Windows 本地演示

完成下方环境配置和依赖安装后，在仓库根目录执行 `.\start.cmd`。先启动本机 PostgreSQL 和 Docker Desktop。脚本会检查 Redis 和 Milvus。
打开 [工作台](http://127.0.0.1:5173) 或 [API 文档](http://127.0.0.1:8000/docs)。进入智能助手，选择与设备型号对应的知识库，提问后展开引用核对原文。生成售后草稿后由客服确认，再到售后工单查看处理记录。

### 环境要求

| 依赖           | 项目配置                                                        |
| -------------- | --------------------------------------------------------------- |
| Python         | 3.12+，使用 uv 与 `backend/uv.lock` 安装依赖                    |
| Node.js / pnpm | CI 使用 Node.js 24、pnpm 10.11.0；前端依赖由锁文件固定          |
| 数据库         | PostgreSQL 16                                                   |
| 会话与队列     | Redis；开发模板使用 `127.0.0.1:6380`，须与实际端口一致          |
| 知识检索       | Milvus 与可用的向量模型；[本地编排](deploy/milvus/compose.yaml) |
| 对话模型       | 已配置的云端模型服务或 Ollama                                   |
| 邮件与解析     | SMTP 用于验证码和邀请；PDF 解析需配置 MinerU                    |

以下命令从仓库根目录开始。先准备数据库、Redis 和所需外部服务；Docker 不是直接运行开发服务的必需条件。

### 1. 安装与配置

```powershell
cd backend
uv sync --locked --dev
if (!(Test-Path .env)) { Copy-Item .env.example .env }
cd ../frontend
pnpm install --frozen-lockfile
cd ..
```

编辑 `backend/.env`，按 [配置模板](backend/.env.example) 填写连接与凭据。模板中的空值必须按所用功能补齐，不能直接作为生产配置。

| 配置组       | 主要设置                                                                      |
| ------------ | ----------------------------------------------------------------------------- |
| 应用访问     | `FRONTEND_BASE_URL`、`TRUSTED_ORIGINS`、`COOKIE_SECURE`                       |
| 数据与队列   | `DB_*`、`REDIS_*`、`CELERY_BROKER_URL`、`STORAGE_ROOT`                        |
| 身份与邮件   | `AUTH_CODE_SECRET`、`SMTP_*`                                                  |
| 模型与解析   | 云端/Ollama 对话配置、向量服务配置、`MILVUS_*`、MinerU 配置                   |
| 生成入口限额 | `CHAT_USER_CONCURRENCY`、`CHAT_WORKSPACE_CONCURRENCY`、分钟请求及每日轮次配置 |

认证密钥至少 32 字符。密钥不进入版本库；网页保存模型配置后，按 [模型配置说明](docs/configuration.md) 管理持久配置与环境初始化值。

### 2. 初始化数据库

```powershell
cd backend
uv run alembic upgrade head
uv run python -m scripts.setup_agent_checkpoints
cd ..
```

迁移和检查点初始化使用同一目标数据库。升级已有环境前先备份，不在多个应用实例启动时并发执行迁移。

### 3. 启动开发环境

Windows 推荐从仓库根目录使用统一启动器：

```powershell
.\start.ps1 -Check
.\start.ps1
```

启动器管理 API、普通 Worker、维护 Worker、单实例 Beat 和前端；检测到项目重复进程或端口占用时拒绝重复启动。统一模式关闭 API 热重载，修改后端代码后需重启对应项目进程。

其他环境或需要分别管理进程时，在独立终端的 `backend` 目录启动：

```text
uv run python -m scripts.serve_api
uv run python -m app.jobs.worker
uv run python -m app.jobs.worker --maintenance
uv run python -m app.jobs.beat
```

前端在 `frontend` 目录执行 `pnpm dev`。开发入口为 `http://127.0.0.1:5173`，API 文档为 `http://127.0.0.1:8000/docs`。前端 Vite 代理将 `/api` 转发到 API；访问来源必须包含在可信来源配置中。

### 4. 首次使用

1. 配置可用 SMTP，完成邮箱注册或登录。
2. 创建工作空间与产品，建立知识库并上传资料。
3. 等待解析、索引与发布完成，再进行知识问答。
4. 从助手生成售后草稿，核对并确认后进入工单处理。

空间所有者不会自动获得平台管理员身份。首个平台管理员通过维护 CLI 按明确用户 UUID 初始化，并留下审计；操作方法见 [平台模块说明](docs/configuration.md)。

## 部署与运维

提供 Linux 镜像与 Docker Compose，包含 Web、API、两类 Worker、单实例 Beat、PostgreSQL、Redis 及单次迁移任务。Milvus、模型、邮件与解析服务按目标环境接入。默认HTTP开发入口由Nginx提供；生产HTTPS通过独立Compose覆盖配置挂载证书，证书签发和续期由企业证书平台或ACME客户端负责。

- [部署指南](deploy/app/README.md)：环境变量、镜像构建、编排、同源代理与 HTTPS。
- [运维手册](docs/operations-runbook.md)：发布前检查、备份、恢复、回滚及故障处置。
- [Milvus 编排](deploy/milvus/compose.yaml)：本地检索依赖；不作为已加固的生产配置。

### 健康与监控

| 入口                                          | 语义                                                                                      |
| --------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `/health/live`                                | 进程存活，不访问外部依赖                                                                  |
| `/health/ready`                               | 检查 PostgreSQL 与 Redis；不可用返回 `503`                                                |
| `python -m scripts.report_operations`         | 只读汇总队列、执行与模型失败信号，告警时非零退出                                          |
| `python -m scripts.monitor_operations --once` | 单次检查数据库、Redis、Milvus、磁盘与现有运维信号；去掉 `--once` 持续探测并输出变化及恢复 |

监控由企业现有采集和通知系统接入；仓库不自动向外发送告警。就绪成功不代表模型、SMTP、解析服务或全部 Worker 正常。

### 数据保护与发布

- 备份同时覆盖数据库、原文件与解析产物；解密所需密钥单独保管。恢复后重建并核验向量索引，再开放知识问答。
- 生产使用 HTTPS 与受限网络，不直接公开 PostgreSQL、Redis 和 Milvus。`TRUSTED_PROXY_IPS` 仅填写实际可信代理地址，不能配置为任意来源。
- 发布应固定已验收镜像摘要，记录应用、迁移与配置版本。应用镜像回退不会自动回退数据库结构。
- 数据保留工具当前仅提供候选报告。正式归档、永久删除和备份到期联动，需先确定企业政策并完成相应实现及验收。

## 开发与验证

### 检索与回答评测

[售后题集 v6](backend/evals/results/eval_aa5091982d6b4d54a20316365299e46d/result.json) 的 80 道可答题中，31 题用于选参，49 题保留评测。三组开发集 Recall@3 相同，按开发集 MRR@3 选用 baseline。下表只展示保留集，P95 仅计缓存查询向量后的 Milvus 检索。

| 配置 | 文档 Recall@3 | MRR@3 | P95 |
| --- | --- | --- | --- |
| baseline | 91.84% | 0.8095 | 8.11 ms |
| small-diverse | 93.88% | 0.8197 | 8.9 ms |
| small-rrf20 | 93.88% | 0.8299 | 8.21 ms |

两种小分块配置在本次保留集上都比基线高 2.04 个百分点。配置同时改变了多个参数，不能单独归因于 RRF，也没有据此更换默认参数。

[Qwen-Plus 的 6 次回答测试](backend/evals/results/model_15d3bca4818a4e3c81c04aef80782501/result.json) 复用已检索片段，输入共 8,468 tokens，输出共 598 tokens。回答阶段耗时中位数 6.67 秒，5 份摘录通过校验，1 份被拦截。样本不含完整网页请求链路，未记录实际账单，摘录匹配也不等于语义正确。

按[仓库保存的北京区单价](backend/evals/qwen-plus-pricing-cn.json)做情景估算，若全部按非思考模式、无折扣计费，这 6 次生成约为 (8,468 × 0.8 + 598 × 2) / 1,000,000 ≈ 0.008 元。此估算不含向量化、工具调用和其他业务开销。

### RAG 回答链路实测

在固定的 v6 题集上，对 49 道可答、8 道不可答保留题分别运行三轮。每题从现场生成查询向量、Milvus 混合检索到 Qwen-Plus 生成与引用校验，全程串行，不含建库、登录、浏览器和历史改写。

| 提示策略 | 可答题通过引用校验 | 不可答题有摘录 | P50 | P95 |
|---|---:|---:|---:|---:|
| 逐字摘录 | 27/49 | 0/8 | 2.75 s | 9.83 s |
| 段落编号与自然语言指令并存 | 7/49 | 0/8 | 2.45 s | 4.49 s |
| 单一段落选择指令 | 43/49 | 1/8 | 1.43 s | 1.96 s |

最终版由服务端按来源和段落编号还原原文，57 次输入 68,603、输出 990 tokens。不可答题中有一次引用了“不提供承诺”的资料。引用通过仅表示可追溯，不保证答对。多轮观察涉及同一题集，属于工程回归，缺少独立盲测。

在 backend 运行 `python -m scripts.live_holdout --run` 会调用计费接口并创建一次性 Milvus 库。运行 `python -m scripts.summarize_holdout <结果目录>/result.json` 离线统计，ms 为总耗时，retrieval 为检索耗时，数组依次为中位数和 P95。

### 本地性能验证

2026-12-22，Windows 开发环境，PostgreSQL 12.3。服务启动后在 `backend` 目录运行
`python -m scripts.local_profile`（使用项目虚拟环境）。[脚本](backend/scripts/local_profile.py) 只读业务表，索引对照使用会话临时表。

| 项目 | 条件 | 结果 |
| --- | --- | --- |
| 就绪检查 `/health/ready` | 8 并发，预热 8 次后计 400 次 | 400 次就绪，76.39 请求/秒，P50 98.97 ms，P95 126.21 ms |
| 工单动态 SQL | 同一连接，预热 1 次后查 50 次，每次返回 3 行 | P50 0.138 ms，P95 0.28 ms |

就绪检查访问 PostgreSQL 和 Redis。SQL 只计单次列表查询及取回结果，不含登录、权限检查和网络接口。两项都不能代表模型回答速度或生产容量。

**索引对照实验**　按工单动态的筛选与排序方式，在临时表生成 10 万行，分为 20 组，保留相同时间戳。
先建单列筛选索引，再增加对应 `(ticket_id, created_at DESC, id DESC)` 的复合索引。仅投影 ID 和创建时间，取前 21 行。
每组预热一次，用 `EXPLAIN (ANALYZE, BUFFERS)` 采样 11 次，两次返回的行及顺序一致。
执行时间中位数从 1.822 ms 降至 0.021 ms，计划从 Sort 变为 Index Only Scan。
该结果只适用于本次合成数据和查询投影。业务表较小，未增加永久索引，实际部署前应复核完整查询及索引写入成本。

**回归验证**　后端 476 项通过，另有 75 个子测试通过。PostgreSQL / Redis 隔离集成测试 13 项通过，前端 14 项通过。新增空游标用例，显式传空值时返回错误，避免误读第一页。

以下命令在 `backend` 目录运行。安装前端依赖后，质量入口可统一执行前后端检查。

```powershell
# 默认离线回归，不读取本机 .env，不连接真实模型或数据库
uv run pytest -q

# Ruff、Python/前端格式、前端行为、类型构建与后端离线回归
uv run python -X utf8 -m scripts.check_code_quality

# 显式集成测试：准备 PostgreSQL/Redis，只清理自身隔离夹具
uv run pytest tests/integration --integration -q

# 真实浏览器、模拟业务 API；需先运行前端及安装浏览器
uv run python -X utf8 -m scripts.check_frontend_states_ui
uv run python -X utf8 -m tests.ui.check_select
```

[CI 配置](.github/workflows/ci.yml) 包含离线质量检查、隔离 PostgreSQL/Redis 集成、迁移差异检查、模拟 API 浏览器回归以及依赖与凭据模式扫描。远端是否已运行、分支是否要求检查通过，应以实际仓库设置和运行记录为准。

真实模型、真实语料检索、Linux 部署与恢复演练独立执行，不混入默认离线回归。模型评测可能调用外部供应商并产生费用，按 [评测指南](backend/evals/README.md) 显式启用。具体测试入口见 [测试指南](backend/tests/README.md) 和 [测试职责索引](docs/testing.md)。

## 项目结构

```text
backend/
  app/
    api/            公共 HTTP 入口与路由聚合
    modules/        认证、空间、产品、知识、对话、智能体、工单和平台领域
    integrations/   文件、邮件等外部适配
    jobs/           异步任务与调度入口
    prompts.toml    提示词正文
  migrations/       数据库迁移
  tests/            离线单元、显式集成与 UI 检查
  scripts/          初始化、诊断、运维与显式演练 CLI
  evals/            固定评测数据、指标及实验结果
frontend/
  src/              页面、领域组件、公共组件、状态与请求契约
  tests/            前端行为回归
deploy/             镜像、Compose 与代理配置
docs/               项目、架构、开发与运维文档
```

## 安全与协作

- 服务端执行认证、CSRF、空间隔离与资源权限检查；资源编号或模型工具输出不能代替授权。
- `.env`、访问令牌、私钥、上传资料、业务备份及本地运行产物不得进入版本库。
- 问题反馈应包含版本、复现步骤、预期/实际行为及脱敏日志；不要在公开 Issue 中提交漏洞利用细节、凭据或客户数据。安全问题通过维护者的非公开渠道联系。
- 修改业务行为时补充相应回归，保持 Schema、服务、前端契约和迁移一致；提交前运行适用检查。
- 本仓库尚未声明软件许可证；如需使用、修改或再分发，请先联系维护者确认授权范围。

## 文档索引

| 文档                                         | 用途                               |
| -------------------------------------------- | ---------------------------------- |
| [项目说明](docs/project.md)                  | 功能、角色、流程与实施边界         |
| [架构说明](docs/architecture.md)             | 模块职责、数据事实与权限边界       |
| [部署指南](deploy/app/README.md)             | 容器构建、配置与环境差异           |
| [运维手册](docs/operations-runbook.md)       | 发布、监控、备份恢复及故障处置     |
| [前端开发规范](docs/frontend-development.md) | 公共组件、状态与界面约束           |
| [测试指南](backend/tests/README.md)          | 离线、集成、浏览器与演练入口       |
| [评测指南](backend/evals/README.md)          | 检索、回答质量、实验数据与适用限制 |

生产采用前仍需完成真实规模容量标定、独立业务质量评测、SLA/升级与数据保留规则、告警接收演练、异地备份和目标网络验收。既有演练结果不作为生产 SLA 或合规认证。
