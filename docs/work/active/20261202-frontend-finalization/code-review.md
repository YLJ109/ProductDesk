# 代码审查 · 全站前端收尾、提示词与重启

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

本批行为、测试质量、仓库规范由独立探针只读检查。规范12/12、相关模拟页面、真实隔离平台/模型/用量页面、真实头像数据库回滚以及云端/本地最小模型探测通过；CI未运行，未提交或合并。测试证据见docs/frontend-finalization.md。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| repo-guard | 是 | 通过 | 115 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 跳过 | 0 | 0 | 0 | 0 | 本批仅局部布局/文案和等价提示词外置，行为探针已检查相关调用，未单独执行影响探针。 |

### 问题详情

#### [medium] 诊断报告写入失败会跳过测试数据清理

新增 finally 先创建报告目录并写 JSON，随后才清理本次草稿和确认工单。磁盘满或输出目录不可写时，文件异常提前退出 finally，留下已保存的测试记录。建议将报告写入包在 try 中，并把现有精确数据库清理放入其 finally。

- 问题 ID：behavior-review-1
- 位置：backend/scripts/check\_agent\_draft\_live.py:212
- 状态：已处置（reconciled）
- 处理说明：已只读复核 check\_agent\_draft\_live.py:219-253：报告 mkdir/组装/write\_text 放入 try，现有数据库精确清理进入其 finally；报告写入抛错仍执行清理，保留异常关联工单的断言未变。新增 prompt\_version 为固定版本字符串，tool\_names 只追加预定义四个工具名，不包含工具实参或业务正文。未运行磁盘故障注入；依据更新后 Python 异常控制流排除原跳过清理路径。

<details>
<summary>代码依据与验证记录（展开）</summary>

check\_agent\_draft\_live.py:211-225 新增 recorder.finish、Path.mkdir、write\_text；数据库清理位于其后的 SessionLocal/事务块。可达输入为使用 --run --confirm 保存并确认测试草稿后，test-artifacts/model-stability 目录不可写或磁盘耗尽；Path.mkdir/write\_text 抛 OSError，Python 顺序执行语义使后面的清理块不再执行。现有联合过滤只清理本次记录的边界正确，本 finding 仅针对新增诊断步骤阻断清理的局部后果。静态推演，未运行故障注入。

</details>


reconciliation：total=0 / done=0 / pending=0
<!-- code-review:probes:end -->

## 3. 范围与限制

worktree模式，base=65ed92d772d0d49263c294baf80a54c0c2077ee6。实际只审本轮Profile/平台/模型/用量布局与文案、公共toolbar/间距、操作图标、requestError动态上限与技术错误fallback、等价提示词字段外置及最小模型探测。大量既有dirty源码不属于本轮全量审查。快照固定当前文件哈希，不能当作全部历史代码都已审查。

用户最后要求删用量介绍/时间范围/底部说明/无关跳转，已复验并由行为探针补审。功能统计口径保留在文档，无模拟数据填充真实空页面。

## 4. 测试与验收

静态测试质量检查相关脚本断言；增量行/分支覆盖率未测量，没有对应报告。模拟测试、隔离真实数据库与浏览器、真实模型服务区分记录。最小供应商探测不等于所有生产场景稳定性保证；P8不在本批范围。已授权重启的项目API/前端/两Worker/Beat运行正常。


最新增量：气泡执行详情/复制合并底栏、模型顶部工具栏/成功说明删除、工单公共边距，以及调用上限/模型不可用的安全错误分类；未知错误仍脱敏。真实供应商售后场景复测超时，不宣称模型稳定性问题已根治。新增同行坐标断言与14项对话流检查通过。


本轮稳定性增量：prompt .5减少重复产品查询；真实流式诊断白名单参数与阶段计时；摘要写失败清理缺陷已修复。真实云端全工具+确认一轮通过，独立样本routing超时，本地对照缺prepare_ticket未通过，均保留记录。详见p7-learning-progress.md末尾；不能把本批检查通过当作模型稳定性整体通过。


2026-12-02 增量复审：仅真实草稿脚本增加脱敏 HTTP 阶段白名单，异步断言通过，behavior-review/test-coverage 无新增发现。真实全链两次均在首个业务模型响应头等待超时，未调用工具；不能宣称稳定性修复。细节以 P7 最新记录为准。
