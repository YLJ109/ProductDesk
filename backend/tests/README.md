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
