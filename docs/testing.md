# ProductDesk 测试指南

## 分层与边界

| 层级           | 入口                                                    | 依赖与副作用                                           |
| -------------- | ------------------------------------------------------- | ------------------------------------------------------ |
| 离线           | tests/unit，含legacy回归                                | 默认不读本机.env、不连真实服务                         |
| 集成           | tests/integration --integration                         | 显式PostgreSQL/Redis，随机隔离对象，结束只清理自身夹具 |
| 前端行为       | frontend/tests                                          | Node执行实际状态/请求逻辑，替换外部边界                |
| 浏览器         | scripts.check_frontend_states_ui、tests.ui.check_select | 真实浏览器、模拟业务API，需前端服务                    |
| 部署/恢复      | 显式运维演练CLI                                         | Docker和隔离环境；可能创建服务或调用向量模型           |
| 模型与检索评测 | backend/evals                                           | 显式启用真实调用，可能产生费用                         |

默认pytest只发现tests/unit。不要自动收集整个scripts目录，以免误执行真实维护操作；不要将集成和离线检查放在同一pytest进程。

## 常用命令

backend目录：

```text
uv run pytest -q
uv run python -X utf8 -m scripts.check_code_quality
uv run pytest tests/integration --integration -q
uv run alembic check
uv run python -m scripts.check_repository_secrets
```

frontend目录：

```text
pnpm test
pnpm format:check
pnpm build
```

浏览器先启动前端，设置TEST_BASE_URL；TEST_BROWSER_CHANNEL留空使用Playwright Chromium，本机可指定已安装Edge。命令为`uv run python -m scripts.check_frontend_states_ui`、`uv run python -m tests.ui.check_select`。

## 契约与迁移

OpenAPI声明成功响应模型与SSE协议；分页、空值、处理活动、错误和版本冲突属于契约。contracts内JSON用于显式回归脚本；变更基线必须解释兼容影响，不能仅更新快照让测试变绿。

集成夹具使用随机PostgreSQL schema及限定Redis前缀；禁止清理真实业务记录。迁移验证既检查新库升级，也检查模型差异；历史字段不因模型遗漏就自动删除。

## 冻结评测的跨平台一致性

评测SHA256针对原始文件字节。Git默认换行转换会使Windows工作区与Linux检出的文件不同，即使JSON语义相同也会破坏冻结验证。

`.gitattributes`对`backend/evals/after-sales*.json`禁用自动文本转换，保留冻结时原始字节。不要重新计算哈希掩盖变更；更新数据必须新建明确版本和冻结记录。提交前核对Git索引/提交中的文件哈希，不能只检查工作区。

真实评测方法见[评测入口](../backend/evals/README.md)。正常结束、合法引用编号、摘录匹配和独立语义正确性分别报告，不能互相替代。

## CI与结果解释

GitHub Actions区分quality与integration。quality执行依赖/凭据模式扫描、前后端规范与离线回归，以及模拟API浏览器检查；integration使用临时SQL/Redis，执行迁移、差异和真实隔离集成。

本地检查通过不代表远端Linux通过；CI失败应读取实际失败步骤，先复现根因，不通过跳过检查或加大超时掩盖问题。远端分支保护需独立配置，不由工作流存在自动保证。

当前已有463项后端离线回归及75子测试、14项前端行为、13项SQL/Redis隔离集成和浏览器专项记录。数量是该版本的实测快照，后续以运行输出为准；小型恢复与健康冒烟不等于生产RPO/RTO或容量认证。
