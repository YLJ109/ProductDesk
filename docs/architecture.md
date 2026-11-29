# 前后端结构与维护说明

更新：2026-11-29。旧版集中式认证代码见 Git 提交 `db5f860`。

## 已完成功能的库复用约定

- PDF 解析通过 `mineru-open-sdk`，项目 `rag/mineru_client.py` 只衔接受限字节输入、临时文件、业务异常和 ParsedDocument；统一入口按扩展名分流。当前适配保留整篇 Markdown，不虚构页码。模拟测试通过不等于云端验收。
- MinerU 仅保留接口地址、密钥和轮询等待上限配置。SDK 0.2.5 公共接口不接受单次请求超时、轮询间隔，已删除两项无效配置。上传下载由 SDK 管理，资源上限、任务心跳尚待后续实现。
- 前端倒计时使用 VueUse `useIntervalFn`，根据截止时间计算剩余秒数；菜单、下拉框和文档页的浏览器事件使用 `useEventListener` 自动清理。业务提交、离页保护和键盘操作仍由原组件处理。
- SQLAlchemy、Pydantic、Argon2、Celery、Redis、Axios、Vue Router 继续承担已有职责；邮件和日志保留标准库。已完成的 UI 样式保留，不整套替换组件库。
- 文本切分、Embedding、Milvus 检索、预览和 Agent 属于后续阶段，本轮没有添加实现。

## 后端

当前采用按业务模块组织的结构。模块内部保留分层，公共基础设施在模块外复用。

```text
backend/app/
├── main.py                  HTTP 应用入口
├── api/                     总路由、健康检查
├── core/                    全局配置、日志、Redis 连接
├── db/
│   ├── base.py              ORM 模型基类
│   ├── session.py           数据库引擎、会话及依赖
│   └── model_registry.py    统一注册所有模型
├── integrations/
│   ├── email.py             邮件服务接入
│   ├── storage.py           文件存储接入
│   └── exceptions.py        邮件、存储异常
├── jobs/
│   ├── celery_app.py        队列配置、日志信号
│   └── worker.py            Worker 启动入口
├── common/
│   ├── exceptions/base.py   共享业务异常基类
│   ├── web/                 公共依赖、Cookie、HTTP 异常转换
│   └── utils/               路径、安全、图像、上传校验工具
└── modules/
    ├── auth/                用户与登录认证
    ├── workspaces/          空间、成员、邀请
    ├── products/            产品业务
    ├── knowledge/           知识库、文档、版本、任务
    ├── rag/                 解析、切分、索引、检索（待实现）
    └── agent/               工具调用与编排（待实现）
```

后台任务目录现增加 `jobs/maintenance.py`（共享超时扫描编排）和 `jobs/beat.py`（定时投递入口）。`worker.py --maintenance` 只消费维护队列，普通 Worker 只消费解析队列；启动方式见 [后台任务说明](background-jobs.md)。

业务模块保留 api/models/schemas/repositories/services 子目录，exceptions.py 保存本领域异常。已有模块含多个实体，不为模仿示意图压成大文件。知识库 tasks.py 保持在模块内，调用业务层；jobs 只负责执行基础设施，不预建空 tasks 目录。

业务层管理事务，仓储层不提交。模型从 app.db.base 导入 Base；新增模型在 db/model_registry.py 注册。API、Worker、Alembic 共用注册入口，不依靠路由导入碰巧加载模型。

公共异常基类在 common/exceptions/base.py，具体异常归属业务模块或 integrations；common/web/exception_handlers.py 统一映射为 HTTP 响应。公共接口依赖继续放 common/web/dependencies.py，总路由保持 api/router.py。

启动 API：`uv run python -m app.main`。启动 Worker：`uv run python -m app.jobs.worker`。Worker 的 solo 模式仅供本地开发。

此次仅调整代码组织，不修改接口地址、数据库表结构，也不生成数据库迁移。旧路径不保留转发模块；以下历史路径仅供追溯，以本节为准。

## 前端

```text
frontend/src/
├── main.ts / App.vue           应用入口
├── router/index.ts             路由实例、身份检查与页面标题
├── router/routes.ts            页面地址与布局配置
├── api/                        HTTP 请求与 CSRF 处理
├── types/                      认证、产品、拼图数据类型
├── views/
│   ├── LoginView.vue           登录、注册后设置密码、人机验证流程
│   ├── PasswordResetView.vue   重置密码流程
│   └── ProductsView.vue        产品加载、保存、归档与分页
├── components/
│   ├── layout/                 AppHeader、AppSidebar、AppContent，由 App.vue 组合
│   ├── auth/
│   │   ├── AuthLayout.vue      Logo、卡片与认证布局
│   │   ├── CodeLoginForm.vue   邮箱验证码表单
│   │   ├── PasswordLoginForm.vue 密码登录表单
│   │   ├── PasswordSetupForm.vue 首次设置密码表单
│   │   └── SliderVerification.vue 拼图交互与服务端验证
│   ├── products/
│   │   ├── ProductForm.vue     新增/编辑表单
│   │   └── ProductTable.vue    列表、分页与操作事件
│   └── common/AppIcon.vue      共用 SVG 图标
├── composables/useCountdown.ts 倒计时与销毁清理
├── utils/
│   ├── password.ts             密码格式检查
│   └── requestError.ts         提取可展示的接口错误
└── styles/
    ├── base.css                全局样式
    └── auth.css                认证样式
```

页面持有业务状态，表单通过 `v-model` 更新输入、通过事件请求提交；表格通过事件通知页面编辑、归档或翻页。倒计时由页面持有，因此切换登录方式不会清零。首次设置密码凭证和人机票据只在内存保存。

产品列表、分页、筛选和增改归档状态由 `composables/useProducts.ts` 管理；`ProductsView.vue` 保留空间路由协调、弹窗组合和布局。组合函数接收当前空间编号和空间忙碌状态，切换空间时清空产品状态并使旧请求失效。

产品编辑使用独立表单以及打开时的版本快照，取消不改变列表。组件拆分不改变接口字段或乐观锁行为。

已清理未被业务引用的 `HelloWorld.vue` 及其三个专用模板图片。全局样式在 `main.ts` 导入一次，组件专属样式使用 scoped。

## 旧新位置

| 原位置 | 现在的位置 |
|---|---|
| `api/auth.py` | `api/routes/auth/`，另提取 Cookie 与异常处理 |
| `services/auth.py` | `services/auth/` 的五个职责模块 |
| `repositories/auth.py` | `repositories/auth/` 的四个存储模块 |
| `components/SliderVerification.vue` | `components/auth/SliderVerification.vue` |
| `components/AuthIcon.vue` | `components/common/AppIcon.vue` |
| `style.css`、`auth.css` | `styles/base.css`、`styles/auth.css` |
| 页面重复倒计时 | `composables/useCountdown.ts` |

应用和测试直接导入实际模块，未增加旧模块转发层。

## 阅读路径

- 重置验证码：`api/routes/auth/password.py → services/auth/codes.py → repositories/auth/codes.py + utils/mailer.py`。
- 密码登录：`api/routes/auth/login.py → services/auth/login.py → repositories/user.py + utils/security.py + repositories/auth/passwords.py`；成功后签发会话并写 Cookie。
- 产品编辑：`ProductForm.vue` 发出提交事件，`ProductsView.vue` 调用 `api/products.ts`；后端依次进入 `api/routes/products.py → services/product.py → repositories/product.py`。

## 注释与格式

- 函数名已经说明的动作，不重复注释。
- 不明显的参数和单位使用简短行尾注释。
- 并发、一次性凭证、数据库提交后清理等约束保留原因说明。
- 删除“新增/修改/第几步”等历史标签；语法教学放在学习记录。
- Python 使用 Ruff，行宽 120；Vue/TypeScript/CSS 使用 Prettier。短签名单行，超过行宽自动换行。

```powershell
# backend 目录
uv run ruff check app tests
uv run ruff format --check app tests

# frontend 目录
pnpm format:check
pnpm build
```

## 本轮验证

运行产品、认证、密码登录/重置、滑块七套回归（190 项断言），以及验证码摘要、用途、并发消费、密码与首次设置密码六个专项脚本。浏览器集成扩展至 20 项，增加注册、首次设置密码、切换表单保留倒计时、产品新增/编辑/取消/归档。数据库测试回滚；SMTP 出口替换，未发送真实邮件。

浏览器请求通过测试桥接调用实际 FastAPI、PostgreSQL 与 Redis，不等同于生产网络部署测试。截图复核覆盖手机认证页面及桌面产品表单和列表。自建拼图不宣称具备专业反机器人识别能力。

本轮不改变数据库表结构或请求/响应字段，不需要新增迁移。未新增 P3 工作空间、成员权限、文档上传或 RAG 功能。


## API 与基础配置目录整理（2026-11-27）

- 原 app/config.py、database.py、redis_client.py 移入 app/core/；业务异常现按模块拆分至 app/exceptions/。
- 原 api/auth/、health.py、products.py、workspaces.py 移入 api/routes/。
- 原 api/cookies.py、exception_handlers.py 移入 app/web/。
- 同步修改应用、测试、脚本与 Alembic 环境文件的导入；未保留旧路径转发文件。
- config.py 使用 parents[2] 定位 backend，真实 .env 位置与内容不变。
- 本次静态验收：78 个 Python 文件语法通过，全部应用模块可导入；移动前后 OpenAPI 定义完全一致。
- 本次未执行数据库/API 回归，由用户运行现有测试；不代表历史测试中的旧产品路径已经适配 P3。
- 启动方式仍为 uv run python -m app.main，不需要新增数据库迁移。


### 共用控件样式（2026-11-28）

- base.css 统一颜色变量、链接与 visited 状态、表单焦点、文件选择按钮、禁用态和表格悬停；active 样式限定为 badge，避免误影响导航。
- AppSelect 统一空间、产品状态、成员角色、知识库可见范围及关联产品选择。菜单使用浏览器 Popover 顶层展示，支持键盘、选中标记、外部点击关闭和禁用态。父组件通过 options 和 v-model 使用。
- AppDialog 统一标题区域和关闭按钮；知识库链接与文档面包屑使用明确的交互样式。
- 构建通过，模拟接口浏览器回归覆盖产品、知识库、上传、邀请及登录返回流程；桌面和手机截图检查通过。未调用真实邮件接口。
