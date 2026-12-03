# ProductDesk Nginx容器部署

## 服务与前提

Web镜像使用Nginx托管Vue产物，并将/api与/health原路径代理到API。编排还包括PostgreSQL、Redis、两类Worker、单实例Beat及迁移任务。Milvus、对话/向量模型、解析与SMTP按环境配置。

## 本地HTTP

从仓库根目录执行，已有.env不要覆盖：

```powershell
if (!(Test-Path deploy/app/.env)) { Copy-Item deploy/app/.env.example deploy/app/.env }
docker compose -p productdesk-app -f deploy/app/compose.yaml --env-file deploy/app/.env config --quiet
docker compose -p productdesk-app -f deploy/app/compose.yaml --env-file deploy/app/.env build
docker compose -p productdesk-app -f deploy/app/compose.yaml --env-file deploy/app/.env up -d
```

模板默认SERVER_NAME=localhost、HTTP_PORT=8088、回环绑定，访问http://localhost:8088。先填随机数据库密码、足够长度的认证密钥和实际外部连接，不能直接使用占位值。开发5173/8000进程不属于该Compose项目。

默认不监听HTTPS，也不自动生成证书。Nginx模板通过受限envsubst只替换SERVER_NAME和HTTPS_PORT，保留Nginx自身变量。

## HTTPS与生产域名

1. 将SERVER_NAME设为真实域名，FRONTEND_BASE_URL/TRUSTED_ORIGINS设为实际HTTPS来源，COOKIE_SECURE=true。按目标网络设置BIND_ADDRESS、HTTP_PORT和HTTPS_PORT，通常为80/443。
2. 由企业证书平台或ACME客户端准备完整证书链fullchain.pem和私钥privkey.pem，放在deploy/app/certs。该目录被Git和Docker构建忽略，不把密钥烘焙进镜像。
3. 叠加HTTPS配置，只读挂载证书与TLS模板：

```powershell
docker compose -p productdesk-app -f deploy/app/compose.yaml -f deploy/app/compose.https.yaml --env-file deploy/app/.env config --quiet
docker compose -p productdesk-app -f deploy/app/compose.yaml -f deploy/app/compose.https.yaml --env-file deploy/app/.env up -d
```

HTTP以308保留方法、路径和查询重定向至外部HTTPS端口。HTTPS支持TLS1.2/1.3。证书缺失或不匹配时Nginx启动失败，不回退为无证书HTTPS。证书续期由外部体系负责，更新后在同一组Compose参数下执行`exec web nginx -t`再`exec web nginx -s reload`，并实测域名和证书到期时间。

不要将私钥、完整环境、Compose展开配置或容器环境打印到公共日志。隔离演练自签证书不等于公网证书验收。

## 代理与边界

- 静态深层路由回退首页；API/health错误保持上游状态，不返回SPA页面。
- Nginx与API总请求体均21MiB，业务文档仍20MiB；413不靠放大限额解决。
- SSE关闭响应缓冲、缓存和压缩，客户端断开向上游传播；写请求不自动重试。90秒代理读取限制是相邻读取的空闲上限。
- Origin/Cookie/CSRF与Host保留，转发IP/协议由入口覆盖。API的TRUSTED_PROXY_IPS仅信任明确代理地址，不能配置为任意来源；已有外部网关时另验完整信任链。
- Docker DNS动态解析API，API容器地址变化后不依赖旧解析结果永久生效。
- 数据库、Redis、Milvus不直接公开，Linux内网地址不要假定存在host.docker.internal。

## 验证与升级

在backend运行`uv run python -m scripts.check_nginx_deployment`，创建随机隔离HTTP/HTTPS代理，检查路由、查询、安全头、21MiB限额、SSE和断开；不访问业务数据或真实模型。CI也执行该检查。

完整应用镜像先构建，再显式运行`check_delivery_deployment --image-tag <同批标签>`。生产发布固定镜像摘要，备份后单次迁移；镜像回退不自动回退结构。`down`保留卷，删除卷不是日常重启方法。

详情见[运维手册](../../docs/operations-runbook.md)和[配置说明](../../docs/configuration.md)。

官方依据：[Nginx代理与缓冲](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)、[HTTPS配置](https://nginx.org/en/docs/http/configuring_https_servers.html)、[官方镜像](https://hub.docker.com/_/nginx)。
