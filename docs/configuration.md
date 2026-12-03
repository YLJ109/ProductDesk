# ProductDesk 配置与模型

## 配置来源

环境变量字段和部署示例以[backend/.env.example](../backend/.env.example)、[部署模板](../deploy/app/.env.example)和`app/core/config.py`为准。仅提交模板，不提交实际.env。

- 环境：访问来源、HTTPS Cookie、数据库/Redis、文件路径、SMTP、模型/解析连接、加密密钥、允许主机及部署差异。
- 网页：平台默认云端/本地对话连接；持久配置存在时优先于首次启动环境值。
- 代码：固定业务与安全策略。不要以环境变量绕过固定权限、版本和校验规则。

SESSION_TTL_SECONDS、PRELOGIN_TTL_SECONDS、INVITATION_TTL_SECONDS、CHAT_INPUT_MAX_CHARS按部署加载；新会话使用新TTL，已有Redis会话按原TTL到期。client-config仅公开必要输入限制，不能返回凭据。

## 模型管理

平台管理员在`/platform/models`维护一套云端OpenAI兼容连接和一套本地Ollama兼容连接，并选择默认连接。普通账号无权读写平台配置；空间所有者身份不自动成为平台管理员。

数据库单行配置带版本；首次并发写入由事务锁保护，版本不符返回冲突。密钥用MODEL_CONFIG_ENCRYPTION_KEY加密，API和审计不回显。留空保留原值，显式清除才移除；密钥须稳定保管，丢失后无法解密。

每轮对话获取运行时快照，网页保存只影响后续轮次，不改写生成中的配置。客户端在当前轮作用域释放，不全局缓存异步连接跨事件循环复用。

连接URL限定协议和部署允许主机，禁止userinfo/query/fragment、重定向及任意主机代理。云端通常要求HTTPS；回环测试例外仍受校验。新增内网主机由部署者配置MODEL_ENDPOINT_ALLOWED_HOSTS。连接测试使用固定短提示，不发送业务资料；成功不等同于工具调用、流式用量或完整业务兼容。

向量模型和MinerU不随对话模型切换。向量维度与已有集合须一致，更换模型/维度需要独立索引迁移及相关性验证。

## 生成治理

CHAT_USER_CONCURRENCY、CHAT_WORKSPACE_CONCURRENCY控制并发；用户/空间分钟请求和空间每日轮次用于限制入口。达到限额返回429，依赖失败返回503。并发释放不重置速率与轮次计数；这些设置不承诺费用预留或结算。

输出token、输入字符、单次模型请求与整轮执行截止是不同限制。不能靠延长超时或无界重试处理供应商稳定性问题。真实账单未知时保持未知。

## 提示词

正文唯一入口为`backend/app/prompts.toml`，`app/core/prompts.py`只读加载并验证版本及非空文本。业务代码引用get_prompt，不维护另一份正文；动态问题和资料作为受限消息模板输入。

修改正文同步集合版本，随代码发布/回滚。禁止写入凭据、客户隐私或真实账号身份。无资料拒答、历史不冒充来源、草稿不等于正式建单等约束需要回归；身份、授权、状态与幂等始终由代码及数据库保证。

知识回答使用结构化number/title/content来源，程序核验摘录与归属后展示；标题和正文内伪编号不能改变来源边界。原始模型输出不能绕过校验。离线模板验证不等于真实模型质量，见[测试指南](testing.md)。

## 平台管理员初始化

先建立普通账号，再由有维护权限的操作人在backend目录运行：

```text
uv run python -m scripts.bootstrap_platform_admin --user-id <明确的用户UUID> --reason <操作原因>
```

该入口用于首个平台管理员初始化，保留审计；不按邮箱猜测身份，不通过公开HTTP接口提权。其他管理操作遵循平台权限和会话/CSRF规则。

## Nginx入口与证书

Compose通过SERVER_NAME指定域名，HTTP_PORT/HTTPS_PORT映射外部端口。默认只启用HTTP；生产HTTPS叠加deploy/app/compose.https.yaml，挂载fullchain.pem和privkey.pem。Nginx不自动签发/续期证书，由企业证书平台或独立ACME客户端维护，更新后先nginx -t再reload。私钥不写入源码、镜像或示例。

Nginx覆盖客户端提供的X-Forwarded-For、X-Real-IP与协议头；API仅信任TRUSTED_PROXY_IPS明确列出的代理，不能使用任意来源。容器内使用Docker DNS动态解析API，避免API容器地址变化后长期保留旧地址。已有外部网关时需按完整链路另行配置，不能盲目信任客户端转发头。
