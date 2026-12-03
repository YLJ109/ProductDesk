# ProductDesk 容器部署

本批提供 Linux 镜像、独立数据库/队列、应用服务编排、同源前端与 API 代理。Milvus 为外部依赖，模型、PDF 解析和邮件须配置自己的服务；就绪检查仅覆盖 PostgreSQL 与 Redis。

## 服务分工

| 服务 | 作用 |
| --- | --- |
| web | Caddy 托管 Vue 构建产物；保持 /api 原路径代理至 API |
| api | Uvicorn 应用进程，非 root，无宿主机公开端口 |
| worker | 资料解析/索引，Linux prefork 子进程 |
| maintenance | 独立维护队列，处理过期任务 |
| beat | 唯一定时调度进程，不要扩容成多个副本 |
| migrate | 单次 Alembic 迁移及 LangGraph 检查点初始化，成功后才启动应用 |
| postgres / redis | 独立命名卷，均不暴露宿主端口 |

上传文件由 API 和 Worker 共享 files 卷；数据库、队列、Beat 状态、TLS 证书分别持久化。镜像排除本机 .env、上传数据、测试产物和虚拟环境。API 信任代理头仅限本部署私有网络，不能额外将 API 端口公开。

## 本地隔离验收

在项目根目录将 `.env.example` 复制到 `deploy/app/.env`，填写随机数据库密码及至少 32 字符的认证密钥。不要复制开发数据库配置；默认创建独立 PostgreSQL。

```powershell
docker compose -p productdesk-p8 -f deploy/app/compose.yaml --env-file deploy/app/.env config --quiet
docker compose -p productdesk-p8 -f deploy/app/compose.yaml --env-file deploy/app/.env build
docker compose -p productdesk-p8 -f deploy/app/compose.yaml --env-file deploy/app/.env up -d
docker compose -p productdesk-p8 -f deploy/app/compose.yaml --env-file deploy/app/.env ps -a
```

本地使用 http://localhost:8088，必须与 SITE_ADDRESS、前端地址及可信来源保持一致；本配置以 localhost 匹配 Host。已有 5173/8000 开发服务不受影响。`.env` 中 IMAGE_TAG 如设为 p8，则构建及启动都会使用相同标签。构建完成后再启动，不能将尚未导出的本地镜像当成远端仓库镜像。

应用容器验收（backend 目录）：`uv run python -X utf8 -m scripts.check_deployment_live --fault`。该脚本固定只操作 productdesk-p8 项目；故障演练临时停止其 Redis/PostgreSQL，finally 恢复。不要将真实业务数据放入此验收项目后再无条件执行故障测试。

2026-12-02 实测：空库迁移及检查点成功，API 非 root、无内置 .env，两类 Worker 响应、共享卷读写通过；Redis 停机就绪 503 约 14.84 秒，PostgreSQL 停机约 1.02 秒，存活始终 200，恢复后就绪 200。DNS 重试已限制，但 Redis 客户端默认重试仍叠加等待；30 秒是验收脚本观察窗口，不是生产修复或接口时限保证。此问题保留待收紧，不能宣称故障响应已达到生产时延目标。

需要检查故障时只查看指定服务日志，不在共享终端输出完整 `compose config` 或容器环境变量，以免暴露配置凭据。

## 流式代理验证

```powershell
docker compose -p productdesk-proxy-check -f deploy/app/smoke/compose.yaml up -d
cd backend
uv run python -X utf8 -m scripts.check_deployment_proxy
```

使用原 Caddyfile 和隔离的模拟上游，检查 SPA 深层路由、API 404 不被首页吞掉、Cookie/Origin/CSRF 传递、POST SSE 按间隔到达，以及客户端断开向上游传播。不是模型质量测试。完成后在项目根目录执行以下命令清理此专用夹具：

```powershell
docker compose -p productdesk-proxy-check -f deploy/app/smoke/compose.yaml down
```

Caddy 对 text/event-stream 自动即时刷新。本配置不使用负 flush_interval，避免改变请求取消语义；也不设置覆盖应用生成时限的总流超时。90 秒只限制等待响应头，响应体生成仍由应用预算管理。

## Linux 服务器配置差异

- SITE_ADDRESS 设置为实际域名，例如 `support.example.com`（示例不是可用地址）；BIND_ADDRESS 改为服务器需要监听的地址，HTTP_PORT=80、HTTPS_PORT=443，域名解析和防火墙先准备好。
- FRONTEND_BASE_URL 与 TRUSTED_ORIGINS 改为同一个实际 HTTPS 来源，COOKIE_SECURE=true。Caddy 自动证书须可访问 ACME 服务及验证端口；本地 HTTP 验收不能证明公网证书成功。
- Linux 不默认提供 host.docker.internal。MILVUS_URI 必须填写容器可访问的内网 Milvus 地址并配置对应认证；不要将 Milvus、Redis 或 PostgreSQL 直接开放公网。现有 deploy/milvus 是本地开发配置，不当作已加固生产部署。
- 配置真实 SMTP、模型和 MinerU 凭据后才可验收登录邮件、问答及 PDF。当前示例邮件值是占位，不应触发邮件业务。
- 生产发布锁定实际验证的镜像摘要。现有基础镜像标签指定版本系列，标签仍可能更新；本批不等于供应链审计。数据库最小权限账号、备份恢复和升级回滚在 目标环境单独实施，不宣称已完成。
- 升级前备份数据库及上传文件，单独执行 migrate 并核对成功后更新其他服务；不要在运行中的多实例应用启动钩子里并发执行迁移。切回旧镜像并不自动回滚数据库结构。
- `down` 保留命名卷；`down -v` 会删除数据，不作为日常重启命令。

## 官方依据

- [Compose 启动依赖及完成条件](https://docs.docker.com/compose/how-tos/startup-order/)
- [Caddy 反向代理、流式刷新与取消行为](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

项目范围与未验收条件见[项目说明](../../docs/project.md)，运维和恢复见[运维手册](../../docs/operations-runbook.md)。
