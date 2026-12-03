# 代码审查 · P9 中文评测 v2

> slug: `20261203-p9-evaluation-v2` · 本地工作区，未操作虚拟机。

## 1. 审查结论

<!-- code-review:gate:start -->
问题与探针状态：**无已记录阻塞项**。待处理严重问题 0 条；required 探针失败或错误 0 个。

此结果不代表验收、覆盖率、测试或 CI 等其他条件已全部满足。

覆盖率策略：增量行覆盖率 ≥ 85%；分支目标 80%（仅提示）。
<!-- code-review:gate:end -->

| 验证项 | 状态 | 证据 |
|---|---|---|
| 本地离线回归 | 通过 | 最终387项pytest及79个子测试；新增样本上限6/7测试通过 |
| 格式、类型与构建 | 通过 | check_code_quality 5/5（385项时）；随后仅补2项测试，Ruff/格式通过 |
| 数据集校验 | 通过 | 17份资料、60题、6个多轮题、固定6个回答样本 |
| 真实检索与模型 | 未运行 | 本机Docker引擎不可连接，本批外部模型调用0 |
| 标签独立人工审核 | 待完成 | 仅助手拟定标注，未称金标准 |
| 远端CI | 未运行 | 本轮无提交或推送 |

本轮完成评测工具及数据准备，不宣称检索命中率、答案准确率或模型稳定性提升。

## 2. 发现的问题

<!-- code-review:probes:start -->
| 探针 | required | 状态 | 耗时（秒） | high | medium | low | 说明 |
|---|---|---|---|---|---|---|---|
| behavior-review | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| test-coverage | 是 | 通过 | 0 | 0 | 1 | 0 |  |
| repo-guard | 是 | 通过 | 0 | 0 | 0 | 0 |  |
| impact-analysis | 否 | 通过 | 0 | 0 | 0 | 0 |  |

### 问题详情

#### [medium] 缺少真实模型回答样本数量上限的回归检查

新预检承诺每次最多6个回答，但当前预检参数化测试仅覆盖哈希、版本、缺失、重复、问题和权限，runner仅使用1个样本。删除len(rows)&gt;6保护仍可通过这些断言。建议增加7个不同且均选中样本，断言在load\_runtime\_model前拒绝，并保留6个样本成功的边界。

- 问题 ID：test-coverage-1
- 位置：backend/tests/unit/test\_after\_sales\_quality.py:108
- 状态：已处置（reconciled）
- 处理说明：backend/tests/unit/test\_after\_sales\_quality.py:143新增6/7参数边界回归：6个唯一且全部选中的合法样本成功准备，7个样本在数据版本、SHA256和标签均一致时触发1至6限制，且明确断言load\_runtime\_model未调用。静态复审确认删除数量上限将不能满足异常及未加载断言；本探针未运行测试。

<details>
<summary>代码依据与验证记录（展开）</summary>

backend/scripts/evaluate\_after\_sales.py prepare\_answer\_cases的len(rows)&gt;6为本次新增外部调用数量保护；test\_preflight\_rejects\_inconsistent\_report参数未包含上限，test\_v2\_preserves\_old\_cases\_and\_has\_new\_unreviewed\_holdout只验证固定数据集恰为6条；已静态核对backend/tests相关测试，无7条样本拒绝断言。

</details>


reconciliation：total=0 / done=0 / pending=0
<!-- code-review:probes:end -->

## 3. 审查范围与限制

- worktree模式，base=0214a27b0490994754368f962986f311512cfcfd；最新文件哈希见review-snapshot.json。
- 新批次：evaluate_after_sales.py、benchmark_models.py、after-sales-v2.json、离线readiness记录、test_after_sales_quality.py、README、阶段记录、06号教学图及提示词。快照仍含上批预算/UUID/Dockerfile修复，已按其原范围复核。
- 行为探针核对校验/调用顺序、实际片段与历史、部分失败和结束原因；测试探针核对边界与断言；规范探针核对敏感数据、权限及调用限制；影响探针追踪CLI、兼容函数入口与报告消费者。
- 未改默认检索参数、生产数据库schema或模型配置；未启动Docker、未调用真实模型、未连接或更新虚拟机。没有UI布局变更或截图验收声明。
- 多轮检索明确为当前问句基线，尚未实测改写收益。正常结束生成只说明finish_reason=stop，不是事实完整性判断；语义支持留空待人工审核。

## 4. 测试与验收

保留原36题和语料，新增开发/保留各12题。预检拒绝版本/哈希不符、抽样缺失/重复、越权资料、缺少实际片段和超过6个样本；6允许、7拒绝且发生在模型加载前。回答测试覆盖历史入提示、1024输出上限、length/stop/未知结束、失败部分输出保留及空上下文不调用模型。全文代理需显式选项且独立标注；未知费用、空关键词评分和语义支持不伪造数字。

| 覆盖率指标 | 目标 | 状态 | 结果 |
|---|---|---|---|
| 增量行覆盖率 | 85% | 未测量 | 未提供覆盖率报告 |
| 分支覆盖率 | 80% | 未测量 | 未提供覆盖率报告 |

范围内本地实现、离线校验和回归通过；真实检索、回答及人工审核尚未验证。教学图是计划说明，非完成证据。
