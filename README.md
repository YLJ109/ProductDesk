# ProductDesk

产品知识与售后 Agent 平台，用于逐步实践全栈开发、RAG 和 Agent。

## 技术方向

- 前端：Vue 3、TypeScript、Vite
- 后端：FastAPI
- 数据：PostgreSQL、Redis
- AI：LangChain、LangGraph

## 当前进度

已完成本机产品管理：新增、详情、分页列表、状态筛选、编辑、归档，以及 Vue 页面联调。

编辑和归档使用版本号防止旧数据覆盖。尚未实现登录、团队隔离、文档上传、RAG 和 Agent；当前仅用于本机学习，不作为对外服务。

## 本地启动

前置：Python 3.12+、uv、兼容 Vite 的 Node.js、pnpm，以及已创建的 PostgreSQL 数据库和账号。

在 PowerShell 中执行；数据库账号需要能够执行迁移。前端统一使用 pnpm。

```powershell
# 安装后端依赖
cd G:\PracticalProject\productdesk\backend
uv sync --locked

# 仅首次创建本地配置，已有配置不要覆盖
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 编辑 .env，填写实际数据库连接参数；不要提交密码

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

使用前端终端打印的地址访问 `/products`，通常为 `http://localhost:5173/products`。
接口文档为 `http://127.0.0.1:8000/docs`。Vite 将 `/api` 请求转发到本机后端 8000 端口。

## 验证

```powershell
# 后端：比较模型与数据库结构
cd G:\PracticalProject\productdesk\backend
uv run alembic check

# 接口验收：实际连接 PostgreSQL，测试事务最终回滚
# --with 临时提供测试客户端依赖，不写入项目生产依赖清单
uv run --with httpx python check_product_acceptance.py

# 前端：类型检查及生产构建
cd G:\PracticalProject\productdesk\frontend
pnpm build
```

接口验收期间不要运行其他修改产品数据的操作，以免影响总数断言。
详细范围和限制见 [产品管理阶段验收](docs/P1-acceptance-2026-11-26.md)。
