# 认证结构阅读入口

当前目录、旧新文件对应、调用路径和注释约定见 [前后端结构与维护说明](architecture.md)。

认证已按验证码、登录、密码、会话、人机验证拆分。接口目录为 `backend/app/api/auth/`，业务目录为 `backend/app/services/auth/`，Redis 操作为 `backend/app/repositories/auth/`。

历史集中式实现与说明保存在 Git 提交 `db5f860`；本页不再复制一份目录事实。
