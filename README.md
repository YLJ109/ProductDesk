# ProductDesk

产品知识与售后 Agent 平台，用于逐步实践全栈开发、RAG 和 Agent。

## 技术方向

- 前端：Vue 3、TypeScript、Vite
- 后端：FastAPI
- 数据：PostgreSQL、Redis
- AI：LangChain、LangGraph

## 当前进度

已完成本机产品管理：新增、详情、分页列表、状态筛选、编辑、归档，以及 Vue 页面联调。

编辑和归档使用版本号防止旧数据覆盖。邮箱验证码登录、自动注册、首次设置密码、Cookie 会话和当前用户查询已接通；前端路由守卫已接入。认证按验证码、登录、密码、会话、人机验证拆分在 `services/auth/`；自定义业务异常集中在 `app/exceptions.py`，HTTP 映射集中在 `web/exception_handlers.py`。

密码登录、验证码重置密码、退出登录、产品 API 服务端鉴权以及登录前后的 CSRF 已接通。密码错误三次后要求滑块拼图，由后端验证并签发绑定邮箱和预登录会话的一次性票据。

前端名称为“产品工作台”，使用 AI 生成的 Logo。认证页去除常驻说明，密码格式错误时再提示。

P3 工作空间、团队隔离、邀请与成员管理已完成本机功能验收（用户反馈）。文档上传、RAG 和 Agent 尚未实现；当前仅用于本机学习，不作为对外服务。自建滑块是登录的补充防护，不代表专业反机器人服务的识别能力。

代码位置、重构前后对应关系和学习顺序见 [认证结构阅读说明](docs/auth-structure.md)。

当前阶段进度、与原方案的差异及 P3 数据关系见 [开发计划](docs/development-plan.md)。P3 已完成本机功能验收，下一阶段为 P4 文档处理。

## 本地启动

前置：Python 3.12+、uv、兼容 Vite 的 Node.js、pnpm、已创建账号的 PostgreSQL，以及本机 6380 端口的 Redis。真实发信需可用的 SMTP 邮箱和授权码。

在 PowerShell 中执行；数据库账号需要能够执行迁移。前端统一使用 pnpm。

```powershell
# 安装后端依赖
cd G:\PracticalProject\productdesk\backend
uv sync --locked

# 仅首次创建本地配置，已有配置不要覆盖
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 编辑 .env，填写数据库密码、验证码摘要密钥和 SMTP 配置；不要提交密码。
# AUTH_CODE_SECRET 至少 32 字符，独立于 SMTP 授权码，不要留空。

# 应用数据库迁移，然后启动后端
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

另开一个 PowerShell：

```powershell
# 安装前端依赖并启动开发服务
cd G:\PracticalProject\productdesk\frontend
pnpm install --frozen-lockfile
pnpm dev
```

使用前端终端打印的地址访问 `/login`，通常为 `http://localhost:5173/login`。
新邮箱验证后设置 8～20 位密码，且至少包含一个英文字母或英文符号；已有账号可选择验证码或密码登录。忘记密码进入 `/forgot-password`，重置后旧会话失效，再使用新密码登录。
接口文档为 `http://127.0.0.1:8000/docs`。Vite 将 `/api` 请求转发到本机后端 8000 端口。

CORS 中间件在 `backend/app/main.py`；可信来源通过 `.env` 的 `PRODUCTDESK_TRUSTED_ORIGINS` 配置，与 `api/dependencies.py` 的请求来源检查共用。会话有效期、预登录有效期、密码失败阈值及滑块有效期/限流同样见 `.env.example`。重启后端以加载新增配置；图片拼图依赖 Pillow，执行 `uv sync --locked` 安装。

## 验证

```powershell
# 后端：比较模型与数据库结构
cd G:\PracticalProject\productdesk\backend
uv run alembic check

# 接口验收：实际连接 PostgreSQL，测试事务最终回滚
# --with 临时提供测试客户端依赖，不写入项目生产依赖清单
uv run --with httpx python -X utf8 -m tests.check_product_acceptance

# 认证回归：实际数据库/Redis，替换邮件出口，不实际发信。
uv run --with httpx python -X utf8 -m tests.check_auth_refactor

# 前端：类型检查及生产构建
cd G:\PracticalProject\productdesk\frontend
pnpm build
```

接口验收期间不要运行其他修改产品数据的操作，以免影响总数断言。
详细范围和限制见 [产品管理阶段验收](docs/P1-acceptance-2026-11-26.md)。
其他专项检查命令见 [tests 说明](backend/tests/README.md)。

## 代码维护

后端用 Ruff 统一导入与格式，前端用 Prettier；依赖版本由锁文件固定。

```powershell
# 后端静态检查与格式检查
cd G:\PracticalProject\productdesk\backend
uv run ruff check app tests
uv run ruff format --check app tests

# 前端格式检查与构建
cd G:\PracticalProject\productdesk\frontend
pnpm format:check
pnpm build
```

目录职责、旧新路径、注释约定见 [结构说明](docs/auth-structure.md)。HTTPS 部署时配置 `PRODUCTDESK_COOKIE_SECURE=true`；本机 HTTP 保持默认 false。
