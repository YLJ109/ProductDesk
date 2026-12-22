# ProductDesk 开发指南

## 环境与启动

Python3.12+、uv、Node.js24、pnpm10.11.0；服务依赖PostgreSQL16、Redis、Milvus及已配置的模型/解析/邮件服务。安装、环境模板、迁移和启动命令见[仓库首页](../README.md#快速开始)，不要另维护一套启动流程。

Windows统一启动器为根目录`start.ps1`，检查模式`-Check`；分别启动的模块为`scripts.serve_api`、`app.jobs.worker`、`app.jobs.worker --maintenance`、`app.jobs.beat`。统一API不热重载，前端使用Vite。先检查端口与现有进程，不擅自停止其他项目。

运行 `start.cmd` 时，若依赖端口未就绪，启动器会尝试通过 Docker 补齐服务，请先打开 Docker Desktop。关闭窗口或按 Ctrl+C 将停止本次启动的进程和容器。使用 `start.cmd -Check` 只检查环境。启动器只按本机配置端口匹配 `productdesk-postgres` 和 `productdesk-redis`，并启动项目的 Milvus Compose。自定义名称的数据库或缓存容器请自行启动。

## 目录职责

- backend/app/api：公共HTTP入口和路由聚合。
- backend/app/modules：领域API、Schema、业务服务及持久化。
- backend/app/core、common、integrations：配置、公共协议与外部适配。
- backend/app/jobs：任务基础设施和调度入口。
- backend/migrations：Alembic迁移，业务模型注册见app/db/model_registry.py。
- backend/tests/unit、integration、ui：离线、显式服务集成和浏览器检查。
- backend/scripts：初始化、诊断、维护及需显式运行的演练CLI。
- backend/evals：固定数据集、评测入口说明与结果。
- frontend/src：页面、领域/公共组件、状态、API、类型和公共样式。
- deploy：镜像、Compose及入口代理；docs：现行项目和开发文档。

## 代码规范

Python使用snake_case/PascalCase/UPPER_SNAKE_CASE，TypeScript变量使用camelCase、类型和组件使用PascalCase。接口字段保持后端snake_case；同一领域类型只有一个来源。字段改名同步模型、Schema、服务、迁移、调用方与测试。

Ruff和Prettier目标行宽120；导入置顶，不压缩为难读表达式。注释说明业务约束、单位、事务和副作用，不记录“上一轮/新增”等聊天过程。优先现有能力，避免为小功能自建框架或大量转发层。

## 变更流程

1. 核对实际保存内容、调用方与现有契约，复现问题。
2. 对行为缺口补有意义回归，再改根因；保留授权、CSRF、版本、事务和审计规则。
3. 需要结构变更时新增迁移，并在隔离数据库验证升级和模型差异。降级若丢字段数据，必须说明恢复条件。
4. 运行与改动相适应的检查。界面修改检查桌面/手机及加载、空态、失败、权限和键盘交互。
5. 更新受影响现行文档；提交范围明确，不包含凭据、业务数据和运行产物。

规范入口（backend目录）：`uv run python -X utf8 -m scripts.check_code_quality`。分层验证方法见[测试指南](testing.md)。测试通过不自动证明生产容量或真实模型正确性。

## 接口兼容

响应模型与前端保持一致，错误使用现有detail协议；空值、分页、版本冲突与SSE事件均属于契约。旧知识库ask接口已返回410，消费者应迁移至持久对话消息入口。自动基线在contracts目录，更新前确认是预期协议变更，不能通过覆盖快照隐藏回归。
