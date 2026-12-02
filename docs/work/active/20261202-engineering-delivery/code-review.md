# 代码审查 · ProductDesk工程交付与P8收尾

> slug: `20261202-engineering-delivery`；本地工作区审查，无PR。

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

| 验证项 | 状态 | 证据 |
|---|---|---|
| 本地测试 | 通过 | 352 pytest、79子测试、7真实集成、九组浏览器状态、HTTPS真实业务/向量重建、SQL/文件恢复 |
| CI | 未运行 | Actions配置已保存，本次不推送 |

结论说明：四探针定向静态复核；实际测试由主执行器运行，范围和限制见下文。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| repo-guard | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 通过 | 0 | 0 | 1 | 0 |  |

### 问题详情

#### [medium] 验收脚本清理异常会阻止后续资源及私密配置清理

静态推演：Docker 故障导致 finally 中 logs 或 down 抛异常时，后续 compose.private.json 删除及 Milvus 库清理均不会执行，含真实模型凭据的临时配置会遗留。应让私密文件删除无条件执行，并隔离各项清理错误；尚未实际注入故障复现。

- 问题 ID：behavior-review-1
- 位置：backend/scripts/check\_delivery\_deployment.py:210
- 状态：已处置（reconciled）
- 处理说明：最终快照 de6d73c4d98a2963f442368723529ca6dc59909270362b572df3ea73a7f31bd1 定向静态复核：check\_delivery\_deployment.py:295-329 使用独立 cleanup 包装日志、Compose、私密文件、向量库和客户端清理；任一步失败只记录标签，不跳过后续步骤。create\_database 移入 try，vector\_created 控制已创建资源清理。原异常连锁已修复；本探针未运行测试或故障注入。

<details>
<summary>代码依据与验证记录（展开）</summary>

check\_delivery\_deployment.py:46-62 将运行配置及 get\_secret\_value() 结果写入 environment 并创建随机 Milvus 数据库；:80-81 将配置写入 compose.private.json；:210-222 顺序执行结果写入、logs、down、unlink、Milvus 清理，没有独立 finally。Deployment.run 在 backup\_restore.py:27-40 中 subprocess 超时或非零返回均会抛异常，因此 Docker 不可用时此路径可达。脚本 main 声明只清理本次随机项目，工程交付计划要求真实依赖验证隔离。

</details>

#### [medium] 恢复保护缺少“空数据库、非空文件卷”独立回归

目前损坏包测试在校验和阶段退出，恢复演练的第二次恢复在非空数据库检查退出；两者都没有抵达非空文件卷保护。静态核对表明，若误删该保护，现有已检查的测试仍会通过，而已有文件可能被解包覆盖。补充有效备份、空数据库且文件卷已有文件的用例，断言拒绝并且未执行 pg\_restore 或解包。

- 问题 ID：test-coverage-1
- 位置：backend/tests/unit/test\_backup\_safety.py:27
- 状态：已处置（reconciled）
- 处理说明：最终快照 de6d73c4d98a2963f442368723529ca6dc59909270362b572df3ea73a7f31bd1 静态复核：backend/tests/unit/test\_backup\_safety.py:42–63 新用例构造有效归档及校验和，数据库计数为0、文件卷返回已有文件，要求文件卷非空异常；断言 files 未调用且唯一 run 为 find，能发现删除该保护的错误。同步复核 test\_operations 的目标数据库、已有集合拒绝与关闭连接、告警阈值断言，以及扩展 pytest 收集和两组模型配置替身。未执行测试，运行结果由主执行器提供；覆盖率未测量。

<details>
<summary>代码依据与验证记录（展开）</summary>

backend/scripts/backup\_restore.py:129–130 声明恢复只接受无业务表、无文件的新目标；141–147 先拒绝非空数据库，148–163 再拒绝非空卷。backend/tests/unit/test\_backup\_safety.py:27–39 仅校验损坏包在写入前拒绝；backend/scripts/check\_backup\_restore.py:74–97 完成首次恢复后直接再次恢复，并只接受包含“空库”的异常。限定检索 backend/tests 与 check\_backup\_restore.py 未发现非空卷独立场景。此为静态测试缺口，未执行变异测试。

</details>

#### [medium] 部署验收曾固定旧迁移版本，导致当前新建环境提前失败。

当前已改为比较随镜像发布的 Alembic head，恢复后续 Worker、共享卷及故障验收可达性。

- 问题 ID：impact-analysis-1
- 位置：backend/scripts/check\_deployment\_live.py:65
- 状态：已处置（reconciled）
- 处理说明：主执行器在 check\_deployment\_live.py 内导入 Alembic Config/ScriptDirectory，使用当前 migration head 替代硬编码旧版本；本探针重新读取确认。

<details>
<summary>代码依据与验证记录（展开）</summary>

deploy/app/compose.yaml 的 migrate 执行 alembic upgrade head；b596e23fb748\_workspace\_audit.py:7-8 指向后续迁移。原检查断言 c04e73b98a12；当前 check\_deployment\_live.py:62-65 使用 ScriptDirectory.from\_config(Config(alembic.ini)).get\_current\_head()。静态复核，未执行容器测试。 最终工作树复核仍为动态 head。rebuild\_vectors.py 已改为父编号 keyset 每批100条，Session 退出后才执行向量调用；原容量待确认项已由实现变化消解。

</details>


reconciliation：total=0 / done=0 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

- 模式：worktree；base为本轮初始化记录的HEAD（65ed92d），包含暂存、未暂存及未跟踪新增文件，清单/哈希见review-snapshot.json。
- 实际检查：pytest/CI、检索适配与版本权限、旧入口清理、业务审计事务、备份恢复、向量重建、容器清理、依赖故障、运维报告、前端渲染提取及文档。
- 历史P6—P8累计变更多，未逐行重审全部历史业务代码。没有覆盖率测量，不将测试数量换算百分比。
- 未验证公网证书/公网部署、远端CI、生产资料规模恢复、模型并发容量、真实邮件或多机高可用。供应商本轮通过不代表长期超时根治。

## 4. 测试与验收

| 覆盖率指标 | 目标 | 状态 | 实测结果 |
|---|---|---|---|
| 增量行覆盖率 | 85% | 未测量 | 无百分比证据 |
| 分支覆盖率 | 80% | 未测量 | 无百分比证据 |

项目内验收：pytest分层、可运行CI配置、README/架构/手册、检索资源边界与旧入口清理、P8单机隔离部署/审计/观测/恢复均有源码和本地运行证据。生产外部事项按上述明确边界保留，不冒充已部署。

P8真实结果与命令见 [进度记录](../../../p8-learning-progress.md) 和 [运维手册](../../../operations-runbook.md)。Git本地提交在本门禁完成后执行。
