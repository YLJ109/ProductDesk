# 网页模型配置与环境变量迁移开发说明

## 目标与参考

管理员在平台管理的“模型配置”页面维护一套云端 OpenAI 兼容连接和一套本地 Ollama 兼容连接，保存并选择当前默认连接。模型名可编辑，地址受部署允许列表约束。普通账号不能修改全平台连接或读取密钥。

参考 Open WebUI 的管理连接与本地/云端配置分离：https://docs.openwebui.com/getting-started/quick-start/connect-a-provider/ ，以及 LiteLLM 的数据库模型管理和凭据加密：https://docs.litellm.ai/docs/proxy/configuration/ui 。只采用适合本项目的连接管理，不引入外部网关或整套界面。

## 实施前确定的设计

- 比较“网页改 env 并重启”和“数据库版本配置+每轮快照”，选择后者，比较产物见 docs/work/model-config-design/alternatives.json。
- 平台模块保留 model/schema/repository 分层，新增 model_config.py 集中处理配置、加密、运行时解析和连接检查；RAG 工厂保留为模型客户端适配器。
- 单行数据库配置，云端/本地分别保存地址、模型、超时、输出上限和流式用量开关；版本号防止并发覆盖。初始无记录时复用 env，不自动写入真实密钥。
- 新增 MODEL_CONFIG_ENCRYPTION_KEY，Fernet 加密数据库密钥；密钥不返回浏览器、不写审计、不放 localStorage。留空保持原值，显式清除才移除。
- 平台管理员修改必须通过会话、CSRF、来源校验；修改与无密钥审计同事务。测试连接有时间上限，只使用固定短提示，不发送业务资料。
- URL 允许 http/https，禁止 userinfo/query/fragment；云端要求 HTTPS（回环测试地址除外），允许主机为部署列表及已有 env 连接主机。新增内网或代理主机需由部署者加入 MODEL_ENDPOINT_ALLOWED_HOSTS；不开放任意用户输入 URL 的服务端代理。HTTP 重定向关闭。
- 知识问答与综合助手每轮取得同一运行时快照，修改只影响下一轮；用量元信息取快照，避免模型切换后标错。Embedding/MinerU 不跟随对话模型切换，已有索引不重新构建。
- 不提供任意文件编辑、模型下载或账号提权。不把“模型连接成功”当工具调用与所有业务能力兼容验收。

## 环境变量迁移

本批应用变量统一移除旧的 PRODUCTDESK 前缀，Settings env_prefix 改为空。同步 backend/.env、.env.example、deploy/app/.env 与示例、Compose、启动/验证脚本和可执行文档。保持变量值不变并检查规范化后重复键；不打印 .env 内容。数据库/Redis/Celery 业务名称 productdesk 不改。运行中的旧进程保留原配置，后续按正常流程重新加载新代码；不擅自停止用户进程。

## 验收计划

离线配置验证/密钥不回显、真实隔离数据库版本冲突与审计回滚、两种模型切换影响实际工厂、会话隔离/无权限/CSRF、HTTP 模拟连接与请求上限、真实浏览器桌面和手机、环境变量值等价与规范检查。实际本地或云端模型能力与上述夹具证据分开记录。

## 当前状态

方案已写；具体实现与实际验收在本文件末尾和 P8 进度补记。未在此处预先声明功能完成。


## 环境配置边界（2026-12-02 用户追加要求）

.env 按应用与访问、PostgreSQL、Redis 与队列、认证与邮件、存储、云端、Ollama、向量模型、Milvus、MinerU、模型凭据安全分段，中文注释说明作用。仅有字段的分段才显示，不留下空段。

- 保留部署差异：网络地址、端口、数据库名/用户、可信来源、HTTPS Cookie、存储路径、外部服务模型与凭据、加密密钥和允许连接的主机。日志级别与日志位置属于运行环境差异。
- 固定在代码：Cookie 名称/路径、验证码/验证策略、上传/PDF 限制、切分预算、扫描与补投周期、任务资源限制、检索及智能体预算、默认超时和保留窗口。维护入口为 backend/app/core/config.py，不再在 .env 重复列出；环境来源被明确过滤，不能意外覆盖固定策略。显式 Settings 构造仍用于隔离测试。
- 网页管理：对话供应商、接口地址、模型、超时、生成上限、流式用量能力与凭据；数据库配置优先于首次启动 env。环境中的 LLM/OLLAMA 字段只用于无数据库配置时初始化或迁移，后续可在网页逐步接管。
- 向量模型不归网页对话切换管理。维度需匹配模型和已有集合，不能把维度当作随意调参项。更换需要独立索引迁移。
- 真实密钥没有硬编码；Fernet 密钥必须稳定保管，丢失后无法解密已保存凭据。当前默认保留窗口只用于只读到期报告，不自动删除数据。

前端执行入口：[前端约束](frontend-constraints.md)，根目录 AGENTS.md 强制绑定。模型配置与模型用量已移除正文重复标题。

用户后续调整：SESSION_TTL_SECONDS、PRELOGIN_TTL_SECONDS、INVITATION_TTL_SECONDS、CHAT_INPUT_MAX_CHARS 保留在环境中并实际加载。CHAT_INPUT_MAX_CHARS 默认 2000 字符，独立于最大输出 token；/api/v1/client-config 只公开输入限制供前端同步。修改服务配置需重新加载，已发出的 Redis 会话按原 TTL 到期，新会话使用新值。


## 实现与验收

前后端与迁移 a485d12ea637 已保存，开发库迁移已执行。平台管理 → 模型配置（/platform/models），需要已有平台管理员权限；不自动为普通账号提权。保存即对新轮次生效，不重启 API；首次部署代码与迁移仍需正常重新加载。

实际执行：check_model_configuration 5项，check_settings_boundary 2项，check_prompt_catalog 3项，check_model_runtime_scope 1项，隔离 PostgreSQL/Redis 配置、权限、并发与回滚脚本，以及真实1440/390浏览器切换均通过。网页与模型工厂使用受控离线模型端点，不冒充实际 Ollama 验收。参考来源采用 Open WebUI 连接管理和 LiteLLM 数据库配置/凭据加密模式，详细边界见 P8 最新记录。

每轮使用 model_runtime_scope 管理快照及连接；禁止全局缓存 AsyncClient 后跨 asyncio.run 复用。结束、取消及异常均释放当前轮客户端，独立 RAG 同样覆盖。网页连接禁止重定向和隐式环境代理，不自动发送业务资料进行连通测试。


2026-12-02：环境初始连接与网页保存连接统一使用显式HTTP客户端，不继承系统代理且不跟随重定向；客户端在当前模型轮次作用域释放。坏代理环境下本机HTTP与释放回归通过。这项策略统一不代表供应商超时已经根治，真实全工具链仍有失败记录，详见p7-learning-progress.md末尾。
