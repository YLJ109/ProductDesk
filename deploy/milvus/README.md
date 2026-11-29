# 本地 Milvus

基于官方 Milvus 3.0.5 Standalone Compose，适用于 Windows Docker Desktop 的 WSL 2 Linux 容器。
来源：https://github.com/milvus-io/milvus/releases/download/v3.0.5/milvus-standalone-docker-compose.yaml

本项目改动：项目和容器独立命名；使用 Docker 命名卷；只向本机映射 19530、9091；不向宿主机开放 MinIO 端口；服务随 Docker 自动重启。

在项目根目录执行：

```powershell
docker compose -f deploy/milvus/compose.yaml up -d
docker compose -f deploy/milvus/compose.yaml ps
docker compose -f deploy/milvus/compose.yaml logs --tail 80 standalone
docker compose -f deploy/milvus/compose.yaml stop
```

如果终端位于其他目录，可使用绝对路径（CMD 和 PowerShell 均可）：

```powershell
docker compose -f "G:/PracticalProject/productdesk/deploy/milvus/compose.yaml" up -d
docker compose -f "G:/PracticalProject/productdesk/deploy/milvus/compose.yaml" ps
```

提示找不到 Compose 文件时，检查当前目录或改用绝对路径；提示 `auth.docker.io/token: EOF` 时，检查 Docker Desktop 的网络或代理后重试。

后端连接地址为 `http://localhost:19530`，本地未启用鉴权，Token 留空。9091 是健康检查端口，不是 SDK 连接端口。

数据位于 `productdesk-milvus` 项目下的命名卷，停止或重建容器不需要删除卷。不要使用 `down -v`，该选项会删除持久数据。

MinIO 使用官方本地示例凭据且仅在容器网络内可访问。本配置用于本机开发，不直接用于公网部署。镜像升级前应备份数据并核对 SDK 兼容性。
