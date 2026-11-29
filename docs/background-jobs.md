# 后台解析与超时扫描

更新：2026-11-29。命令均在 backend 目录执行，API 和前端按原方式单独启动。

## 开发环境启动

三个终端分别运行：

```powershell
uv run python -m app.jobs.worker
```

```powershell
uv run python -m app.jobs.worker --maintenance
```

```powershell
uv run python -m app.jobs.beat
```

解析 Worker 消费原队列；维护 Worker 消费同名前缀的 `.maintenance` 队列，避免解析阻塞时超时扫描也被阻塞。Beat 仅投递定时扫描消息，不执行数据库收尾。修改配置后重启相关进程，每个部署只运行一个 Beat。本机 pid 文件降低同路径重复启动风险，不是分布式锁。

## 配置

| 环境变量 | 默认值 | 作用 |
| --- | --- | --- |
| PRODUCTDESK_PARSE_EXPIRY_ENABLED | true | 启用定时扫描；关闭后旧扫描消息也跳过 |
| PRODUCTDESK_PARSE_EXPIRY_INTERVAL_SECONDS | 60 | 每隔多少秒投递扫描 |
| PRODUCTDESK_PARSE_HEARTBEAT_TIMEOUT_SECONDS | 1800 | 无心跳达到多少秒后成为候选，最小 600 |
| PRODUCTDESK_PARSE_EXPIRY_BATCH_SIZE | 100 | 单次最多处理条数，最大 500 |

SDK 上传和下载期间会阻塞心跳；阈值是保守的开发配置，不是严格任务总时限。扫描会再次核对 running、attempt 和心跳截止时间，成功后在同一事务将任务和版本标为失败，保留进度。不自动重跑解析。扫描异常会在 Worker 日志中报告，下一轮再检查。

## 手动检查

```powershell
uv run python -X utf8 -m scripts.expire_parse_jobs --dry-run
```

```powershell
uv run python -X utf8 -m scripts.expire_parse_jobs
```

手动命令仍可显式指定 `--timeout-seconds`、`--limit`，默认 1800 秒、100 条；Beat 从 Settings 读取对应配置。二者共用 app/jobs/maintenance.py 的扫描编排。排队任务补投脚本仍为手动入口，本轮未接入自动调度。

Beat 状态与本机 pid 位于 backend/runtime，已忽略 Git。三个进程用 Ctrl+C 停止。

## 已验证范围

超时数据库测试18项由用户反馈通过；调度、维护任务、队列隔离、开关、异常处理与既有入口等24项模拟测试通过。2026-11-29实际运行期间，只读检查维护节点统计：uptime2327秒时维护任务累计38次，2408秒时39次；观察期间未手动投递，Beat进程存在，配置间隔60秒，确认维护队列持续被消费。统计包含执行尝试，不等同于每次均成功；每轮结果仍以 `parse expiry total=... expired=... skipped=... errors=...` 日志为准。

开发环境通常只需一个解析Worker、一个维护Worker和一个Beat。发现同名节点警告时，在对应终端用Ctrl+C关闭多开的进程，再保留一组；不要按全部Python进程批量结束，以免影响其他项目。
