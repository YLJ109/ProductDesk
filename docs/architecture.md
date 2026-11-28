# 前后端结构与维护说明

更新：2026-11-27。旧版集中式认证代码见 Git 提交 `db5f860`。

## 后端

```text
backend/app/
├── main.py                     应用入口、CORS、中间件、路由与异常注册
├── exceptions.py               集中声明业务异常
├── api/
│   ├── router.py               汇总注册业务接口
│   ├── dependencies.py         数据库/Redis 依赖、登录与 CSRF 检查
│   └── routes/                 接收请求、调用业务层、返回结果
│       ├── auth/               登录、密码、会话、人机验证接口
│       ├── health.py           健康检查
│       ├── products.py         产品接口
│       └── workspaces.py       空间与成员接口
├── web/                        HTTP 公共处理
│   ├── cookies.py              设置与清除 Cookie
│   └── exception_handlers.py   将业务异常转换为 HTTP 响应
├── core/                       公共配置、连接与基础能力
│   ├── config.py               读取 backend/.env
│   ├── database.py             数据库引擎、模型基类、请求会话
│   └── redis_client.py         Redis 连接池
├── utils/                      辅助能力，不负责业务流程
│   ├── paths.py                项目根目录定位、相对路径解析
│   ├── security.py             密码哈希、随机凭证、验证码摘要
│   ├── mailer.py               邮件生成与 SMTP 投递
│   └── human_challenge.py      拼图图像生成
├── services/                   业务规则与事务：auth、product、workspace
├── repositories/               存储操作：auth、product、user、workspace
├── models/                     数据库表映射
└── schemas/                    请求与响应校验
```

调用方向：`api → services → repositories`。API 负责 HTTP；Service 编排业务并管理数据库事务；Repository 执行存储操作。`core` 提供全局配置与数据库/Redis 连接；`utils` 提供路径、安全计算、邮件和图像辅助能力；`web` 处理 HTTP 响应。

`utils` 提供辅助能力：路径解析、密码/验证码计算、邮件发送和拼图生成；权限判断与事务编排仍在 `services`，Cookie 和 HTTP 异常映射仍在 `web`。工具可读取 `core/config.py` 配置，但不反向依赖业务层。`config.py` 只导入不依赖配置的 `utils/paths.py`；`utils/__init__.py` 不批量导入子模块，避免循环依赖。

业务异常统一声明在 `exceptions.py`，不携带 HTTP 状态码。`exception_handlers.py` 集中转换 HTTP 响应，少量按接口区分的提示用于保持已有客户端契约。未知异常不会伪装成正常业务错误。密码格式使用明确的 `PasswordPolicyError`，不在全局捕获所有 `ValueError`。

Cookie 辅助函数只写响应，不访问 Redis。登录轮换与退出撤销由会话业务处理。名称与路径由 config.py 从 .env 读取，设置、读取和删除共用配置；`PRODUCTDESK_COOKIE_SECURE` 默认 false，HTTPS 部署配置为 true。Redis 键格式、验证码用途和有效期规则保留。

认证响应统一禁止缓存，包括校验失败响应。CSRF 仍通过依赖检查，统一异常处理不会绕过它。CORS 与来源检查共用 `trusted_origins`。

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

- 原 app/config.py、database.py、redis_client.py 移入 app/core/；业务异常仍在 app/exceptions.py。
- 原 api/auth/、health.py、products.py、workspaces.py 移入 api/routes/。
- 原 api/cookies.py、exception_handlers.py 移入 app/web/。
- 同步修改应用、测试、脚本与 Alembic 环境文件的导入；未保留旧路径转发文件。
- config.py 使用 parents[2] 定位 backend，真实 .env 位置与内容不变。
- 本次静态验收：78 个 Python 文件语法通过，全部应用模块可导入；移动前后 OpenAPI 定义完全一致。
- 本次未执行数据库/API 回归，由用户运行现有测试；不代表历史测试中的旧产品路径已经适配 P3。
- 启动方式仍为 uv run python -m app.main，不需要新增数据库迁移。
