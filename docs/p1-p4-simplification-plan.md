# P1～P4 代码简化检查

日期：2026-11-29。范围：后端产品、认证、空间和文档处理的主要服务、仓储及公共 HTTP 处理；不是全仓库安全审计。用户补充要求：能使用库就使用库。

## 结论

现有代码已使用 SQLAlchemy、Pydantic、FastAPI、Argon2、Redis 客户端、Celery 和 MinerU SDK。优先减少重复业务检查和不必要的转换；不再引入通用 CRUD 基类、权限框架或任务状态机框架。库负责通用能力，项目代码负责空间隔离、角色规则、版本冲突和失败恢复。

## 按文件处理

以下路径均相对于项目根目录。

| 阶段及文件 | 实际观察 | 处理方式 / 状态 |
| --- | --- | --- |
| P1 `backend/app/modules/products/services/product.py` | 创建与更新重复捕获指定 SKU 唯一约束；归档另有版本检查和重复归档处理 | 核心流程清楚，暂保留。两处短异常判断不足以引入事务装饰器；归档与更新不能强行合并 |
| P1 `backend/app/modules/products/repositories/product.py` | 列表和总数重复空间、状态筛选；更新已直接用 SQLAlchemy 原子条件更新 | 筛选目前很短，暂保留；未来筛选增多再提取模块内查询条件。保留空间与版本条件及返回值刷新 |
| P2 `backend/app/modules/auth/services/codes.py` | 登录和重置已共用 request_email_code / verify_code，通过 purpose 区分 | 已有复用，保留。不同用途验证码不能合并成同一凭证 |
| P2 `backend/app/modules/auth/services/password.py` | 首次设置和重置有相似密码校验，但凭证、数据库更新和清理语义不同 | 保留两条业务流程；继续使用现有 Argon2，不自写加密，也不为两处短校验增加一层框架 |
| P2 `backend/app/common/web/cookies.py` | 登录与预登录重复 Cookie 属性，多次读取相同 Settings | **已实施**：每个函数读取一次 Settings，继续直接调用 Response.set_cookie/delete_cookie；保留三个明确入口，未新增包装函数 |
| 公共 `backend/app/common/web/exception_handlers.py` | HTTP 响应已集中，但认证响应包含按路由名称覆盖的历史契约；有教学步骤注释 | **已实施注册整理**：空间、邀请、文档异常按组注册，移除缩进教学注释；响应函数及路由覆盖规则保留 |
| P3 `backend/app/modules/workspaces/services/workspace.py` | 角色修改、移除成员都先锁空间，再查角色；目标角色限制不同；部分注释逐句复述代码 | **已整理注释与排版**：移除逐句复述，保留字段、角色和锁顺序说明；短调用恢复单行。目标检查仅两处且错误/权限不同，暂不再抽函数 |
| P3 `backend/app/modules/workspaces/services/invitation.py` | 创建、接受邀请均锁空间；接受流程额外锁邀请并在等待后重新检查有效期、邀请人权限 | **已整理**：格式校验改用标准库 re.fullmatch，保留 secrets / hmac；事务与锁后权限检查顺序不变 |
| P4 `backend/app/modules/knowledge/services/document.py` | 文档列表、正文预览、版本列表重复成员与知识库可见范围检查 | **已实施**：同文件私有函数 `_require_readable_knowledge_base`，三处复用；不新增文件，不改变事务边界和对外返回值 |
| P4 `backend/app/modules/knowledge/services/job.py` | 任务查询也检查知识库可见性，但不存在/不可见均需返回任务级错误 | 暂不与文档入口强行合并，避免泄露任务存在性或改变错误响应；版本查询复用 get_job 虽多查一次，先保持正确性 |
| P4 `backend/app/modules/knowledge/services/processing.py` | 开始、完成、失败、超时均同步任务和版本；相似结构包含不同轮次及心跳条件 | 保留明确流程，不改为回调式通用收尾函数。Celery 管消息执行，数据库仍负责业务执行权和原子更新 |
| P4 `backend/app/modules/rag/mineru_client.py` | 已由 SDK 提交/查询/下载，项目轮询补充心跳、执行权和等待截止检查 | 保留必要适配；不能仅为了短代码改回阻塞等待而失去心跳。现有阻塞请求和下载资源限制仍属后续加固项 |

## 已完成的第一处调整

文档读取权限从三份收敛到一份。顺序仍为：检查当前空间有效成员 → 查询当前空间知识库 → 判断内部资料可见性 → 查询文档/版本或列表。不存在与不可见知识库返回相同异常。

权限函数不自行开启事务。预览仍在事务结束后读文件；版本列表仍在事务内完成响应转换。上传、解析任务、数据库结构和真实存储文件未改。

验证：`check_document_list_service`、`check_document_preview_service`、`check_document_versions_service` 共14项测试通过，包含5组列表角色/可见性组合及外部成员拦截；Ruff通过。本次仅执行模拟查询的本地测试，不将这些测试记作真实数据库、Redis、云端或完整 P1～P4 回归。

## 后续顺序

1. 已完成文档读取权限合并，并验证三个读取入口。
2. 已完成 Cookie 配置读取和异常注册整理；后续注释按具体文件清理，不删除必要字段含义和设计原因。
3. P3 注释与邀请格式校验已整理；角色检查无需继续抽象。
4. P1 与 P4 任务状态流程暂保留。发现能由已安装库等价替代的具体代码时，再核对该版本 API 与边界测试，不凭“能用库”更换整套认证或队列机制。

P5 的剩余简化见 `p5-simplification-plan.md`。本轮没有安装新依赖、迁移数据库或提交 Git。

## Cookie 与异常注册验证

直接加载修改前 Git HEAD 对应模块进行对比：31个异常注册映射一致，14种路由名称下共434组状态码、正文和响应头完全一致。6组Cookie检查覆盖登录/预登录/清除、自定义名称/路径/有效期及Secure开关；删除Cookie的动态expires仅比较是否存在，另核对Max-Age=0。Ruff与格式检查通过。均为本地函数验证，无数据库、Redis、真实HTTP或云端请求。

## P3 整理验证与本轮收口

workspace.py 与修改前 HEAD 的语法树一致，说明只改变注释/排版。invitation.py 除文档字符串、标准库导入和凭证格式条件外，语法树一致；11356组长度/字符/位置边界对比与旧条件一致，6组非法输入实际调用业务函数均在开启事务前被拒绝。Ruff与格式检查通过；没有执行真实成员修改、邀请发送或数据库并发回归。

本次P1～P4已完成限定范围检查和收益明确的调整，不再为短代码增加抽象层；不代表全仓库重写或生产安全审计完成。接续P5剩余切分文件中转清理及Embedding/Milvus集成。
