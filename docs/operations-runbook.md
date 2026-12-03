# 部署、恢复与发布手册

P8 定义单机 Compose 的可重复交付边界，不承诺多机高可用。生产密钥、真实资料、数据库转储和运行日志不提交 Git。以下操作由部署维护者在指定环境执行；脚本不会替你停止正在使用的服务。

## 发布与升级

1. 从明确 Git 提交构建后端、前端镜像，使用不可变发布标签；保存上一版本标签、依赖锁文件、迁移版本及模型配置版本。
2. 在隔离环境运行 `uv run python -X utf8 -m scripts.check_code_quality`、`uv run pytest tests/integration --integration -q`。新库执行 `alembic upgrade head` 和检查点初始化；检查 `alembic check` 无模型漂移。
3. 安排维护窗口，阻断所有写入入口，等待/停止 API、解析 Worker、维护 Worker、Beat。核对外部维护脚本也已停写。执行下面的完整备份。
4. 检查迁移 SQL；先跑 Compose migrate 一次性服务，成功后再启 API、Worker、维护 Worker、Beat、Web。依赖健康不等于迁移成功。
5. 逐项验收就绪、登录/CSRF、权限、上传解析、检索、流式回答、工单幂等确认；失败不开放流量。

仅对向后兼容的新增字段/表迁移允许切回旧应用镜像。破坏性迁移或已产生新格式数据时，不盲目 downgrade；停写后将备份恢复到新环境，验证再切流。备份点之后的数据需要单独对账，不声称无损。

## 一致备份

在仓库 `backend` 中运行；项目名、Compose 文件、环境文件和备份目录必须由维护者明确替换。`<...>` 为占位值，不可直接执行。

```text
uv run python -m scripts.backup_restore backup --project <source-project> --compose <absolute-compose.yaml> --env-file <absolute-env> --directory <new-backup-directory>
```

包包含完整 PostgreSQL custom dump（含 agent_checkpoints）、原始/解析文件和 SHA256 manifest。备份目录必须不存在；运行中的写服务会导致拒绝。各存储不支持跨系统原子快照，因此必须保持整个备份窗口停写。

加密密钥（MODEL_CONFIG_ENCRYPTION_KEY）、数据库/供应商凭据、embedding 模型与维度、Milvus 数据库名及运行配置在组织受控密码库另行托管；没有原加密密钥不能解密数据库模型凭据。不要将这些值贴到工单、报告或 Git。文件包含业务资料，应放在受限且加密的备份介质上。

## 恢复与向量重建

1. 创建不同名称的新 Compose 项目，启动 PostgreSQL，准备空文件卷，保持所有写服务停止。恢复目标不能是原项目；数据库与文件任一非空都会拒绝，没有强制覆盖开关。
2. 恢复前校验 manifest、哈希和压缩包成员，拒绝路径穿越、链接和设备节点。

```text
uv run python -m scripts.backup_restore restore --project <new-project> --compose <absolute-compose.yaml> --env-file <restored-env> --directory <backup-directory>
```

3. 恢复原密钥与连接配置。Milvus 是派生索引，本方案不保存其内部存储卷；在 Milvus 创建新的独立数据库，配置恢复部署的 MILVUS_DATABASE。禁止指向 default 或旧业务库。
4. 使用恢复部署镜像和环境运行 `python -m scripts.rebuild_vectors --expect-database <new-milvus-database>` 先核对父片段数，加 `--apply` 执行。工具按100个父片段分批读出并结束数据库事务，再调用 embedding；使用已持久化父编号和当前子片段规则。只恢复当前已发布且未删除文档，拒绝覆盖已有集合。部分失败时保持停服，定位供应商问题，另建新的恢复数据库重做；没有原地覆盖或自动删除。
5. 重建属于重新计算，需保持原 embedding 模型/维度配置；模型变化必须重新做相关性评估。验证检索引用可打开、审批恢复、用量/审计历史和原文件下载，再开放流量。

独立演练：`uv run python -m scripts.check_backup_restore` 创建并清理两个随机 Compose 项目，核验迁移、检查点、审计和文件、拒绝重复恢复。小数据目标为恢复阶段120秒内、备份点已提交测试记录丢失0条；不是生产 SLA。实际业务 RPO 是备份间隔，生产 RTO 还包括供应商重建耗时，必须按企业真实资料规模测量。

## 观测、告警与处置

`/health/live` 只判断进程；`/health/ready` 检查 PostgreSQL/Redis，失败503，不检查供应商或 Milvus。HTTP 日志记录请求编号/路由/状态/耗时；SSE 收尾另记录 request_id、conversation_id、首段正文及全程耗时；任务和 Agent 使用 job_id/run_id 关联。没有完整分布式追踪。

`python -m scripts.report_operations` 是只读快照：排队超过300秒、运行心跳超过30分钟、过期活动执行，或最近一小时至少10次模型调用且失败率达到20%，输出告警并退出1；正常退出0。连接错误直接失败，不冒充零积压。可由企业现有调度系统每分钟调用并按退出状态接入告警；本仓库没有擅自配置外发通知。

- 就绪失败：先查对应依赖与连接容量，不通过无限重试掩盖问题。
- 队列积压：核对 Worker/Beat、队列路由与心跳；补投已注册周期任务，任务领取仍校验状态与轮次。
- 模型失败：看实际调用状态、超时和供应商，保留失败证据；切换模型后重新验证工具调用与用量能力。
- 数据保留：`report_retention` 仅报告到期候选，当前不自动删除。审计和检查点均进入备份；归档/永久删除另按企业保留政策实施。

## 综合验收与 CI

`.github/workflows/ci.yml` 自动配置离线 pytest、格式/构建、真实 PostgreSQL/Redis 隔离集成与浏览器状态回归。真实模型不放入普通 PR 检查，避免泄漏密钥及供应商抖动阻塞所有提交。

构建 `productdesk-api:delivery-20261202` 与 `productdesk-web:delivery-20261202` 后，运行 `uv run python -m scripts.check_delivery_deployment --live`。它创建随机项目、独立 Milvus 库、HTTPS 本地 CA，验证登录至工单的真实链路、向量重建、桌面/手机页面和依赖故障；只删除自身演练资源。需端口18088/18443空闲和已安装 Playwright Chromium。`--image-tag` 可指定其他同批镜像标签。

结果在忽略的 `backend/test-artifacts`。健康接口负载只是40请求、并发4的冒烟，不能当模型并发容量报告；本地 CA HTTPS 不等于公网域名证书上线。GitHub 远端 CI 运行、企业备份调度、通知接入及公网部署须在相应环境另留证据。

## 2026-12-03 接口收紧发布注意

企业整改第1批见 `work/active/20261203-enterprise-review/p1-remediation.md`。应用总请求体21MiB（含multipart开销），业务文档仍20MiB；Caddy配置同上限。两个旧知识库问答HTTP接口返回410，发布前核对外部消费者并迁移会话消息接口。SSE业务正文/来源/草稿延后至最终权限与版本复核后发送，执行进度保持实时。正常环境应完成默认pytest、容器Caddy配置验证、真实页面和隔离集成，再部署；本地代码修改不代表虚拟机已加载。


## 2026-12-03 限流、监控与发布边界

当前整改状态见[CURRENT](CURRENT.md)。`python -m scripts.monitor_operations --once`输出一次依赖与运维状态；去掉--once则每60秒探测，只输出首次、变化和恢复，交给企业已有日志/监控平台采集，不自动外发。`--disk-path`应指向实际资料卷，阈值默认2GiB；没有采集心跳时不能以零积压宣称Worker/Beat正常。

生成入口的CHAT_USER_CONCURRENCY/CHAT_WORKSPACE_CONCURRENCY、用户/空间分钟请求和空间每日轮次见backend/.env.example。Redis不可用返回503；限额返回429；结束释放并发槽、分钟及每日额度不退款。Redis租约TTL为生成总截止加60秒，避免失联永久占槽；这不是供应商费用或token总额度。

Compose的TRUSTED_PROXY_IPS只填实际受信任的反向代理地址，默认127.0.0.1；不要恢复为*。应用容器去能力、no-new-privileges及资源上限需先在目标机器演练。新增工单迁移为增量字段，降级删除字段会丢失新增信息，先导出并按发布回滚方案处理。现有保留报告继续只读；没有企业政策和明确删除范围时不运行永久删除。
