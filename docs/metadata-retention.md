# 用量与平台审计保留策略

适用范围：model_call_usage 与 platform_audit_logs。此文不覆盖对话正文、文件、正式工单、检查点或备份。

## 当前实现

- 模型用量维护窗口默认 90 天，配置 MODEL_USAGE_RETENTION_DAYS；平台审计默认 365 天，配置 PLATFORM_AUDIT_RETENTION_DAYS。两者允许 1～3650 天。
- 上述数字是项目可调整的维护默认值，不是法定保留期或合同承诺。
- report_retention 仅报告，数据库使用 REPEATABLE READ、READ ONLY 事务并设置单条查询 5 秒超时；超时失败不输出伪造零值。大表需要单独核对查询计划和维护时段，不声称所有规模均可在 5 秒完成。
- 在统一 UTC 统计时刻计算 cutoff；created_at 严格小于 cutoff 才计入候选，等于 cutoff 仍保留。报告按记录保存时间统计，输出总量、候选量、最早记录时间，不返回账号、原因、对话或模型输入输出。
- 没有 DELETE/UPDATE、没有 --apply 参数、未接 Beat 或维护 Worker。超过窗口的记录当前仍保留。可查询历史不因报告或配置变更而被隐藏。

## 权限与用途

- 运行脚本属于具有数据库访问权的部署维护操作，不开放公共 HTTP 接口。
- 企业空间用量页面仍只允许有效 owner/admin；平台审计页面仍只允许平台管理员。报告不改变任何应用权限。
- 审计可查询和只读应用接口不等于防篡改存储；数据库超级用户仍有写入能力。

## 运行

在 G:/PracticalProject/productdesk/backend 中执行：

```powershell
uv run python -X utf8 -m scripts.report_retention
uv run python -X utf8 -m scripts.check_retention_report
```

配置默认为只读报告的判定窗口，不需要重启服务来运行新脚本。修改配置前先核对企业的业务要求。

## 后续清理边界

P8 第 5 步先验收备份恢复，再决定历史归档与删除流程。实际清理必须有明确对象、范围、备份、批次上限与操作记录，不能从“有到期候选”推导自动删除授权。当前没有自动清理功能，不称为已经执行完整生命周期管理。

## 本轮证据（2026-12-02）

四项离线测试通过；check_retention_database 在隔离 PostgreSQL 随机 schema 中验证两张表阈值前/等于/阈值后各一条，报告各为总数 3、候选 1；数据库拒绝注入写入且全部记录保留。开发库只读报告两表当前均 0 条，不等于真实供应商用量已产生。测试 schema 已清理。
