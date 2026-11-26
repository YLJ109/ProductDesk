# 认证代码整理与阅读说明

## 当前实现状态（2026-11-27 更新）

在下述结构整理之后，已增加密码登录、验证码重置密码、预登录/正式会话 CSRF、产品接口统一鉴权、退出及自建滑块拼图。首次整理的历史描述不能当作当前未实现清单。

### 本轮新增代码

| 文件 | 职责 |
|---|---|
| `backend/app/core/human_challenge.py` | Pillow 生成随机背景、拼图切片与缺口；目标横坐标仅保存在服务端 |
| `frontend/src/components/SliderVerification.vue` | 模态拼图、鼠标/触摸/键盘交互、缩放坐标换算、换图与错误状态 |
| `frontend/src/types/humanVerification.ts` | 挑战、校验请求与一次性票据的数据类型 |
| `frontend/src/utils/password.ts` | 与后端一致的前端密码格式检查，仅在提交不合规时提示 |
| `frontend/src/auth.css` | 登录和找回密码共用样式，用 gap 管理间距、减少 padding |
| `backend/tests/check_human_verification.py` | 36 项滑块、绑定、限流、过期与并发原子性检查 |
| `backend/tests/check_auth_browser.py` | 浏览器交互与真实 FastAPI/数据库/Redis 集成，支持鼠标和触摸 |
| `frontend/public/brand-logo.png` | AI 生成的透明 Logo，页面和 favicon 共用；提示词见 `docs/brand-assets.json` |

### 已有文件里的改动

- `schemas/auth.py`：分离通用密码字段与登录票据字段；增加挑战、校验和票据响应，重置请求不会接受多余的登录票据。
- `repositories/auth.py`：新增挑战存取、双维度限流、Lua 验证签票、Lua 一次性消费；挑战与票据都绑定邮箱及当前预登录 Cookie。
- `services/auth.py`：密码失败达到阈值时要求一次性票据；验证不清除失败计数，只允许本次再校验密码，成功登录才清零。
- `api/auth.py`：新增 `POST /api/v1/auth/human/challenge` 和 `/human/verify`，要求预登录 CSRF；密码登录传入预登录 Cookie 完成绑定检查。发送登录验证码也统一使用预登录 CSRF。
- `config.py`、`.env`、`.env.example`：挑战有效期、票据有效期、错误次数、每分钟申请上限、最短交互耗时与像素误差。只向本机 `.env` 追加非敏感配置，不更改已有凭据。
- `api/auth.ts`、`api/http.ts`：新增滑块请求，使用预登录 CSRF；密码登录可提交一次性 `verification_token`。
- `LoginView.vue`：第三次失败打开真实拼图；后端确认后保存短期票据，密码请求携带一次并清理。修改邮箱或切换登录方式时清除旧票据。
- `LoginView.vue`、`PasswordResetView.vue`、`ProductsView.vue`、`index.html`、路由：使用中文名称与 AI Logo；认证页移除常驻说明，按错误显示密码规则。浏览器标题跟随页面更新。

### 流程与边界

三次密码失败 → 申请随机拼图 → 拖动并提交原图横坐标/耗时 → Redis Lua 校验位置和有效期 → 签发短期票据 → 密码登录原子消费票据 → 仍需密码正确才能登录。错误密码同样消耗本次票据，不能拿一次人机验证无限猜密码。

挑战默认 120 秒、最多 3 次作答；票据默认 60 秒；默认每分钟每邮箱/每预登录浏览器各最多申请 5 次。刷新拼图撤销该绑定的旧挑战；换邮箱、换浏览器、重放、过期以及 Redis 故障均不能放行。答案不在 JSON 响应中，但验证图像本身用于视觉对齐。

这是自建图形拼图的完整业务闭环，不宣称能阻止专业图像识别、浏览器自动化或分布式攻击。CAPTCHA 应作为限流、密码哈希和服务端鉴权的补充：[OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#captcha)。图像生成使用 [Pillow Image API](https://pillow.readthedocs.io/en/stable/reference/Image.html)。Cookie 的 Secure 仍为本机 HTTP 开发配置，HTTPS 部署需启用。

### 本轮实际验证

认证 27 项、产品 31 项、密码登录业务 19 项、密码登录 HTTP 25 项、重置业务 25 项、重置 HTTP 27 项、滑块 36 项均通过。另有六个专项脚本通过；浏览器与真实后端集成 12 项通过，含鼠标错误/正确拖动、手机触摸、退出、重置和新密码登录。邮件出口替换，未发送真实邮件；测试数据库最终回滚，测试 Redis 键清理。浏览器测试通过应用内转发调用真实 API，不等同于生产网络部署或真实人工识别评测。

前端 `pnpm build`、Python 导入/图像生成、Ruff F/I 检查和格式整理通过。没有数据库结构变更，没有自动 Git 提交或推送。

以下为 2026-11-27 首次结构整理记录。当时只调整分层；之后新增功能以开头的当前状态为准。

## 1. 先看目录，不必一次读完所有代码

```text
backend/
├── app/
│   ├── main.py                  # 创建应用、配置 CORS、安装路由
│   ├── exceptions.py            # 所有自定义业务异常，唯一声明位置
│   ├── api/
│   │   ├── auth.py              # 认证 HTTP 接口、来源检查、Cookie
│   │   └── router.py            # 注册业务模块
│   ├── services/
│   │   └── auth.py              # 认证业务流程，优先阅读
│   ├── repositories/
│   │   ├── auth.py              # Redis：验证码、设置密码凭证、会话
│   │   └── user.py              # PostgreSQL：查找用户、创建用户、保存密码
│   ├── schemas/
│   │   └── auth.py              # 请求与响应的数据约束
│   ├── models/
│   │   └── user.py              # users 表结构
│   └── core/
│       ├── security.py          # 密码规则、Argon2id、验证码与 HMAC
│       └── mailer.py            # SMTP 邮件构造与发送
├── migrations/                 # 数据库迁移，本次没有修改
└── tests/                      # 验证脚本，从 backend 根目录移到这里
```

图中省略产品模块。产品相关文件仍在原来的 api、services、repositories、schemas、models 目录中。

不是每个文件夹只能有一个文件，而是同一个业务在同一层尽量集中。认证的业务流程只找 `services/auth.py`，Redis 数据只找 `repositories/auth.py`。

## 2. 与之前有什么区别

| 之前 | 现在 |
|---|---|
| services/auth.py、login_codes.py、password_setup.py 分别安排账号、验证码、设置密码流程 | 业务流程集中到 services/auth.py，按六个阶段标注 |
| repositories/login_codes.py、password_setup.py、auth_sessions.py 分别操作 Redis | 合并到 repositories/auth.py，分验证码、设置密码凭证、会话三段 |
| services/passwords.py，以及 login_codes.py 中的生成验证码与摘要函数 | 移到 core/security.py，作为计算工具 |
| services/mailer.py | 移到 core/mailer.py，只负责邮件协议 |
| 各 Service 和邮件模块声明自己的异常 | 统一在 app/exceptions.py 声明，API 和业务层导入使用 |
| backend 根目录散放 check_*.py | 移到 tests/，通过 python -m tests.模块名 执行 |

合并完成后删除旧模块，没有保留只转发导入的空壳。项目内部调用方和测试已经改用新路径。

用户表和产品表、数据库迁移、前端、Redis 键前缀、Lua 脚本、验证码摘要格式、Cookie 名称及接口路径均保留。本轮未修改本机 .env。

## 3. 一次验证码登录怎么走

1. 浏览器提交 `POST /api/v1/auth/login/code`。
2. `schemas/auth.py` 的 LoginRequest 校验邮箱和六位验证码。
3. `api/auth.py` 的 login_with_code 调用业务入口，不自行查询用户表或计算密码。
4. `services/auth.py` 的 prepare_email_login 先调用 verify_code 验证邮箱控制权。
5. verify_code 使用 `core/security.py` 计算 HMAC，再由 `repositories/auth.py` 原子比较和消耗验证码。
6. 业务层开启数据库事务，调用 `repositories/user.py` 查找或创建账号，检查禁用状态。
7. 没有密码时，提交账号后签发短期设置密码凭证；有密码时继续签发正式会话。
8. API 层将正式随机会话凭证写入 HttpOnly Cookie，前端决定切换表单还是进入产品页。

HTTP 路由描述“外部怎样调用”，Service 描述“业务先做什么、再做什么”，Repository 描述“具体怎样存取数据”。core 是流程需要使用的计算或邮件工具，不决定账号是否可以登录。

## 4. 业务层的六个入口

| 函数 | 你主要需要理解的规则 |
|---|---|
| request_login_code | 先限制频率，再生成、保存摘要、发送邮件；邮件失败清理本轮摘要 |
| verify_code | 绑定用途计算摘要，正确码只允许成功一次 |
| prepare_email_login | 验证邮箱后查找或自动创建用户，禁用账号不能继续 |
| complete_password_setup | 密码不合规则不消耗凭证；已有密码不能被首次设置流程覆盖 |
| issue_login_session | 只有正常且已经设置密码的账号，才可取得正式会话 |
| get_current_user | 会话存在还不够，账号状态、密码存在性和会话版本也必须有效 |

`session` 是 SQLAlchemy 数据库会话，`client` 是 Redis 客户端；Redis 中的登录会话数据通常叫 stored。三个概念不要因为都出现“会话”而混在一起。

`with session.begin()` 只管理 PostgreSQL 事务：成功提交、异常回滚。它不使 Redis 和 PostgreSQL 组成一个共同事务。临时凭证被消耗后若保存密码失败，需要重新验证邮箱。

## 5. 统一异常文件到底负责什么

所有 10 个自定义业务异常都在 `app/exceptions.py` 中，包含验证码、账号、首次设置密码、邮件和产品异常；共同继承 BusinessError。

三个动作仍然分开：

```python
# exceptions.py：声明失败原因的名字。
class LoginCodeInvalidError(BusinessError):
    """验证码错误、过期或已经使用。"""

# services/auth.py：识别到业务失败，停止当前流程。
raise errors.LoginCodeInvalidError("验证码错误或已失效")

# api/auth.py：决定怎样告诉 HTTP 客户端。
except errors.LoginCodeInvalidError:
    raise HTTPException(status_code=400, detail="验证码错误或已失效") from None
```

异常类集中声明，不代表所有 raise 和 except 都搬到异常文件。业务层仍负责判断，接口层仍负责响应。

Python 自带的 ValueError 和第三方库的 RedisError、数据库异常没有重新定义。它们属于参数或基础服务错误，不能把所有故障都误报成“密码错误”。产品 Service 也已改为导入统一异常，产品路由从 errors 模块捕获。

## 6. CORS 写在哪里

当前配置看 `app/main.py` 和 `app/config.py`：

- 顶部导入 CORSMiddleware，使用 FastAPI 提供的导入路径。
- 可信来源读取 `.env` 的 `PRODUCTDESK_TRUSTED_ORIGINS`，不重复硬编码列表。
- app.add_middleware：允许携带 Cookie；方法为 GET、POST、PUT、DELETE；允许 Content-Type 和 X-CSRF-Token 请求头。

接口层的 check_auth_origin 已统一放在 `api/dependencies.py`，与登录检查一起复用；其职责与 CORS 不同。

## 7. 推荐阅读顺序

先打开 `services/auth.py`，只阅读 prepare_email_login，弄清它调用哪些操作。再回到 `api/auth.py` 找 login_with_code，看请求怎样进入流程、结果怎样返回。之后按需查 `repositories/user.py` 和 `repositories/auth.py`。最后再阅读 security、mailer 和 Lua 细节。

先能讲出“验证邮箱 → 查找或创建账号 → 判断密码 → 创建凭证或会话”就足够，不要求立刻背下所有底层实现。

## 8. 验证与当前范围

在 backend 目录执行：

```powershell
# 27 项认证回归：真实数据库和 Redis，邮件出口替换，不实际发信。
uv run --with httpx python -X utf8 -m tests.check_auth_refactor

# 31 项原有产品接口回归。
uv run --with httpx python -X utf8 -m tests.check_product_acceptance

# 六个专项验证脚本。
uv run python -X utf8 -m tests.check_code_digest
uv run python -X utf8 -m tests.check_code_purpose
uv run python -X utf8 -m tests.check_code_verify
uv run python -X utf8 -m tests.check_password
uv run python -X utf8 -m tests.check_password_setup
uv run python -X utf8 -m tests.check_password_setup_service

# 确认没有新的数据库结构差异。
uv run alembic check
```

这些检查本轮均通过。认证回归与产品验收使用保存点并最终回滚，不证明独立连接提交；验证码脚本额外覆盖八线程只一次成功。Lua 脚本文本与重构前逐字对比一致；模型、数据库和配置源文件与重构前一致。

上述是首次结构整理的验证范围。之后已接通的新功能与本轮实际验证见本文开头的当前状态，不能沿用历史待办判断最新完成度。

当前 Starlette 对 httpx TestClient 的弃用提示未阻塞测试，测试客户端依赖后续可独立升级。
