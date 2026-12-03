# 测试入口与分层

当前推荐入口（backend 目录）：

```powershell
uv sync --locked --dev
uv run pytest -q
uv run pytest tests/integration --integration -q
uv run python -X utf8 -m scripts.check_code_quality
```

默认 pytest 禁用本地 .env、使用离线占位配置，只发现 tests/unit（含迁移后的 legacy unittest 回归）；没有数据库和供应商也可运行。集成检查必须显式 --integration，连接配置从环境读取，在随机 PostgreSQL schema 中验证，结束只清理自己的夹具。不要将两种检查合并到同一 pytest 进程。

浏览器：先启动项目开发/预览服务，设置 TEST_BASE_URL；TEST_BROWSER_CHANNEL 为空使用 Playwright Chromium。运行 scripts.check_frontend_states_ui，属于真实浏览器＋模拟 API。真实 Linux/HTTPS、模型、Milvus、Worker 与工单全链路使用 scripts.check_delivery_deployment --live；备份恢复用 scripts.check_backup_restore。需要 Docker 和对应依赖，详见 docs/operations-runbook.md。

旧的无持久化 Agent ask/ask-stream 路由和测试已退役。工具调用测试由 check_agent_business_graph/model_budget/stream 覆盖；真实模型使用 check_agent_draft_live；页面和完整端到端使用上述新入口。不要把已删除的诊断脚本当验收依赖。历史专项脚本保留供按需验证，不把每个脚本都自动当离线测试执行。

下列是历史专项入口清单，按注明的依赖运行；当前统一入口以上文为准。

# 验证脚本

所有命令都在 `backend` 目录运行。原来的根目录 `check_*.py` 已移动至本目录，不再直接使用旧路径。

```powershell
# 认证接口回归：邮件出口替换，不实际发送邮件。
uv run --with httpx python -X utf8 -m tests.check_auth_refactor

# 产品接口回归：真实 PostgreSQL，最终回滚。
uv run --with httpx python -X utf8 -m tests.check_product_acceptance

# 密码登录与重置：业务和 HTTP 两层，真实 PostgreSQL/Redis，不发邮件。
uv run python -X utf8 -m tests.check_password_login_service
uv run --with httpx python -X utf8 -m tests.check_password_login_api
uv run python -X utf8 -m tests.check_password_reset_service
uv run --with httpx python -X utf8 -m tests.check_password_reset_api

# 滑块：过期、错误次数、邮箱/浏览器绑定、重放、限流及八线程原子性。
uv run --with httpx python -X utf8 -m tests.check_human_verification

# 可选浏览器集成：先在另一个终端启动前端 5174 端口。
# 浏览器已安装时按需通过 --browser-executable 指定 Chromium 路径。
uv run --with playwright --with httpx python -X utf8 -m tests.check_auth_browser --base-url http://127.0.0.1:5174

# 按需运行的专项验证。
uv run python -X utf8 -m tests.check_code_digest
uv run python -X utf8 -m tests.check_code_purpose
uv run python -X utf8 -m tests.check_code_verify
uv run python -X utf8 -m tests.check_password
uv run python -X utf8 -m tests.check_password_setup
uv run python -X utf8 -m tests.check_password_setup_service
```

需要项目的 PostgreSQL、Redis 和本机 `.env` 配置，测试不会输出密钥。仅使用随机生成的测试账号/键，数据库测试事务最终回滚。

产品总数断言期间不要同时进行其他产品写操作。数据库保存点验证不代替独立连接提交与并发测试。


结构整理后，测试直接导入实际认证模块。浏览器脚本共 20 项检查，新增验证码注册、首次设置密码、表单切换保留倒计时及产品新增/编辑/取消/归档；测试账号和产品均回滚。


## P3 收尾回归

产品验收、密码登录和密码重置脚本已使用随机测试空间与所有者成员关系，产品请求统一使用 `/api/v1/workspaces/{workspace_id}/products`。Cookie 名称读取配置。收尾按顺序运行 `check_product_acceptance`、`check_password_login_api`、`check_password_reset_api`、`check_auth_refactor`、`check_human_verification`，命令见上方。

邀请并发专项：`uv run python -X utf8 -m tests.check_invitation_concurrency`。该脚本与保存点测试不同：为保证两个连接可见，会临时提交随机测试账号/空间/邀请，最后按本轮 UUID 清理，不发送邮件。不要在运行中强制中断进程。

2026-12-03企业整改补充：知识库旧/ask和/ask/stream已改为410；check_knowledge_answer_api保留认证/CSRF与退役检查，check_knowledge_stream保留模型摘录缓冲测试。新增tests/unit/test_p1_request_boundaries.py覆盖实际接收字节、multipart清理、最终授权前零业务输出和退役接口；外部服务及调度为替身。Windows事件循环受限时可运行该同步专项，不代表默认异步测试已通过。旧check_knowledge_answer_browser转发当前工作台浏览器入口。

工单整改回归：backend/tests/unit/test_ticket_management_changes.py 覆盖真实差异、完整更新响应与分页契约；frontend/tests/ticketsState.test.mjs 运行真实页面脚本与 Vue 响应式，HTTP/路由模拟。pnpm test 已加入 check_code_quality；这些离线测试不替代真实数据库和桌面/手机浏览器验收。


2026-12-03：纯离线历史用例已迁入tests/unit/legacy，旧命令的现行模块映射见[测试职责索引](../../docs/test-layout.md)。动态下拉浏览器回归为 `python -m tests.ui.check_select`；默认不执行真实服务/浏览器入口。
