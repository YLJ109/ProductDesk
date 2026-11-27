# 前后端结构与维护说明

更新：2026-11-27。旧版集中式认证代码见 Git 提交 `db5f860`。

## 后端

```text
backend/app/
├── main.py                     应用、CORS、禁止缓存策略、异常注册
├── config.py                   环境配置
├── database.py                 数据库连接与请求会话
├── redis_client.py             Redis 连接池
├── exceptions.py               业务异常声明
├── api/
│   ├── router.py               汇总业务路由
│   ├── dependencies.py         数据库/Redis 依赖、身份与 CSRF 检查
│   ├── cookies.py              Cookie 名称、路径、写入与清除
│   ├── exception_handlers.py   异常转 HTTP 响应
│   ├── health.py
│   ├── products.py
│   └── auth/
│       ├── router.py           汇总认证路由
│       ├── login.py            邮箱和密码登录
│       ├── password.py         首次设置密码、重置密码
│       ├── session.py          身份、退出、CSRF Token
│       └── challenge.py        拼图挑战与验证
├── services/
│   ├── product.py              产品规则与事务
│   └── auth/
│       ├── codes.py            验证码申请、用途隔离与核验
│       ├── login.py            自动注册、密码校验与失败限制
│       ├── password.py         密码设置、重置与会话版本更新
│       ├── session.py          登录会话签发、查询、撤销
│       └── challenge.py        拼图挑战与票据流程
├── repositories/
│   ├── product.py              PostgreSQL 产品操作
│   ├── user.py                 PostgreSQL 用户操作
│   └── auth/
│       ├── codes.py            Redis 验证码、发送冷却
│       ├── passwords.py        设置密码凭证、失败计数
│       ├── sessions.py         正式与预登录会话
│       └── challenges.py       挑战、限流、一次性票据
├── models/                     数据库表映射
├── schemas/                    请求与响应校验
└── core/
    ├── security.py             密码哈希、随机凭证、验证码摘要
    ├── mailer.py               邮件生成与 SMTP 投递
    └── human_challenge.py      拼图图像生成
```

调用方向：`api → services → repositories`。API 负责 HTTP；Service 编排业务并管理数据库事务；Repository 执行存储操作。`core` 提供独立计算、邮件和图像能力。

业务异常统一声明在 `exceptions.py`，不携带 HTTP 状态码。`exception_handlers.py` 集中转换 HTTP 响应，少量按接口区分的提示用于保持已有客户端契约。未知异常不会伪装成正常业务错误。密码格式使用明确的 `PasswordPolicyError`，不在全局捕获所有 `ValueError`。

Cookie 辅助函数只写响应，不访问 Redis。登录轮换与退出撤销由会话业务处理。设置和删除共享 Cookie 路径；`PRODUCTDESK_COOKIE_SECURE` 默认 false，HTTPS 部署配置为 true。Redis 键格式、验证码用途和有效期规则保留。

认证响应统一禁止缓存，包括校验失败响应。CSRF 仍通过依赖检查，统一异常处理不会绕过它。CORS 与来源检查共用 `trusted_origins`。

## 前端

```text
frontend/src/
├── main.ts / App.vue           应用入口
├── router/index.ts             路由、身份检查与页面标题
├── api/                        HTTP 请求与 CSRF 处理
├── types/                      认证、产品、拼图数据类型
├── views/
│   ├── LoginView.vue           登录、注册后设置密码、人机验证流程
│   ├── PasswordResetView.vue   重置密码流程
│   └── ProductsView.vue        产品加载、保存、归档与分页
├── components/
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
| `api/auth.py` | `api/auth/`，另提取 Cookie 与异常处理 |
| `services/auth.py` | `services/auth/` 的五个职责模块 |
| `repositories/auth.py` | `repositories/auth/` 的四个存储模块 |
| `components/SliderVerification.vue` | `components/auth/SliderVerification.vue` |
| `components/AuthIcon.vue` | `components/common/AppIcon.vue` |
| `style.css`、`auth.css` | `styles/base.css`、`styles/auth.css` |
| 页面重复倒计时 | `composables/useCountdown.ts` |

应用和测试直接导入实际模块，未增加旧模块转发层。

## 阅读路径

- 重置验证码：`api/auth/password.py → services/auth/codes.py → repositories/auth/codes.py + core/mailer.py`。
- 密码登录：`api/auth/login.py → services/auth/login.py → repositories/user.py + core/security.py + repositories/auth/passwords.py`；成功后签发会话并写 Cookie。
- 产品编辑：`ProductForm.vue` 发出提交事件，`ProductsView.vue` 调用 `api/products.ts`；后端依次进入 `api/products.py → services/product.py → repositories/product.py`。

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
