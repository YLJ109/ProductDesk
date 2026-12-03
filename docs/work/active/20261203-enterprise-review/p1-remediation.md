# 企业规范整改第1批：P1接收与输出边界

日期：2026-12-03。承接用户“那就开始吧”，本批直接实施审查R01/R02/R03。未扩展到生产发布、目录整体搬迁或其他P2/P3项；保留原有未提交改动。

## 已实现

| 问题 | 修改 | 行为与限制 |
|---|---|---|
| R01 上传解析前无总量限额 | common/web/body_limit.py、main.py、core/config.py、Caddyfile | 应用层按Content-Length预检，并独立累计实际分块；21MiB总请求体、20MiB业务单文件；multipart最多1文件、2字段、单普通字段64KiB。未知/伪造长度同样受限，超限停止消费并由解析器关闭临时文件 |
| R02 正文先发后复核 | conversations/streaming.py | 正文、来源、草稿先缓冲，完成生成并复核当前知识库权限和来源版本后发送；生成失败或验证前停止时不发送/保存未验证正文。执行进度仍按实际状态实时输出 |
| R03 旧入口绕行 | knowledge/api/knowledge_bases.py | /ask和/ask/stream明确410并标记deprecated；保留登录、CSRF，完全不调用检索/模型。正常会话仍使用既有预算与用量链路 |

固定请求大小策略继续维护在Settings，不新增重复.env业务参数；Caddy同为21MiB，需要随同发布。网关语法已对照[Caddy官方文档](https://caddyserver.com/docs/caddyfile/directives/request_body)，当前镜像为2.10.2。本轮未能访问Docker守护进程，不能宣称网关配置已在容器加载验证。

上传修复保证未授权请求也有接收上限，不声称未授权请求完全不占用缓冲资源。没有新增全局排队或无限重试；来源/正文在最终发送批次开始前做一次权限及版本快照检查，不承诺撤回已经合法送达的数据。账号全局会话撤销与网络断开竞态不冒充本批真实集成验收。

## 可见行为变化与兼容

- 知识问答与综合助手保持SSE事件格式，但业务正文、来源、草稿不再在最终复核前显示。生成中可见真实执行进度；停止时若仍未验证，则历史中只有停止状态，没有未验证的部分回答。复核后发送阶段断开可保留已经完整生成、通过校验的回答。
- 现有前端实际使用conversations接口，本轮没有改页面代码或布局；没有新增页面旁白。
- 仓库旧演示脚本manage_p5_demo.verify改为创建临时知识会话、发送消息、最后软删除本次会话；用量与历史按既有保留规则保留，不做物理删除。仅修改脚本，未运行真实演示资料操作。
- 旧弹窗浏览器检查转到当前check_frontend_states_ui入口。旧HTTP测试改为检查410及保留认证，模型原文缓冲测试仍保留。
- 如有仓库外调用者，发布前必须迁移：先POST /api/v1/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/conversations，body为mode=knowledge；再POST同路径/{conversation_id}/messages/stream，body为content与新的request_id。仍需Cookie与X-CSRF-Token。不存在自动回退到无预算旧接口的路径。

## 测试与实际证据

新增test_p1_request_boundaries.py，直接驱动真实ASGI应用、FastAPI路由/认证依赖、Starlette表单解析和业务流式生成器；数据库/Redis/模型及线程池调度为明确替身。无网络与事件循环的直接驱动遇到真实异步I/O会失败，不静默外连。

覆盖：缺失/伪造长度、实际分块超限、声明超限不读取、非法或重复长度、精确边界、断开、单/多文件、普通字段数量与长度、已创建临时文件关闭、两个旧端点的401/403/410和零模型调用、OpenAPI退役状态、两种对话模式撤权零业务事件、来源先于正文、失败/停止清空未验证内容。

最终专项结果见本批收尾补记。质量入口前4步通过（Ruff、465个Python文件格式、前端格式、类型/264模块构建）；第5步pytest仍在120秒上限超时，与前轮Windows socketpair/事件循环初始化阻塞相同位置附近。本轮未重置系统网络或放大超时，未把质量门禁写成5/5。

未验收：实际浏览器状态、真实SQL/Redis、供应商、完整取消调度、容器Caddy及虚拟机发布。Docker API返回permission denied，没有申请提升权限或修改用户进程。既有服务未重启。

## 复现命令

backend目录，已有环境可直接调用；使用uv时仍需宿主缓存权限正常：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest tests/unit/test_p1_request_boundaries.py tests/unit/test_grounding.py tests/unit/test_cost_quote.py -q -k 'not failed_stream'
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_code_quality
```

第一条明确排除一个依赖事件循环的旧failed_stream测试；并未从项目默认测试中删除它。默认全量仍需在正常运行环境通过。后续还需运行真实页面/隔离集成以及Caddy验证，才能安排上线。

## 完成标准与接续

本批完成标准为三个入口缺陷已修改、针对性离线回归通过且兼容变化有文档；生产验收不在当前完成声明内。下一批按审查R04/R08/R09/R10/R11/R12优先修工单无效保存、旧数据、详情覆盖、未保存输入、操作人和会话恢复；目录职责整理在行为回归稳定后实施。

**必掌握**：表单字段的长度限制不是请求体总量限制；清空最终数据库正文不能撤回已发出的网络事件；未使用的HTTP入口仍是对外能力，必须正式退役或统一治理。本批助手已直接修改，无待手写代码；上面的验证命令可复制。


## 第3批发现的测试隔离修正

本批全量测试实际运行后发现手动复用异步TestCase的夹具清理未执行，污染后续来源版本回归；已改同步patch清理并断言函数还原，34项组合回归通过。历史专项数字保留其当时范围，最终全量结果见p3-activity-identity-auth.md。未修改来源校验业务规则。
