# P7 第 1/7 步：执行记录与输入输出

教学源码直接在对话输出，本文件不保存代码块。后端业务由用户手写。

## 本轮文件

1. 新增 backend/app/modules/agent/models.py：AgentRun 执行记录模型。
2. 在 backend/app/modules/agent/schemas.py 末尾追加 AgentRunStatus、AgentRunCreate、AgentRunRead、AgentRunResume，保留原有模型与顶部导入。
3. 在 backend/app/db/model_registry.py 注册 AgentRun。
4. 验证脚本由助手创建：backend/scripts/check_agent_run_model.py。

## 必掌握

- 对话消息保存问答，执行记录保存身份和业务状态，官方检查点保存图内部运行进度。
- request_id 防同一发送重复创建；单会话活跃执行唯一索引防同一会话并行执行，二者用途不同。
- thread_id 由执行记录 id 转为字符串派生，不重复存储，也不能作为登录凭证。
- draft_version 固定进入等待时的草稿版本，不重复保存草稿内容。
- 状态取值约束由数据库检查；合法状态转换和身份绑定在第 2 步 Service 中实现。

## 状态与验收

当前源码已在对话提供，待用户保存及实际验证。助手曾对教学代码做内存预演，6项检查通过，未验证实际模型注册或数据库迁移。
保存后先运行 check_agent_run_model，再生成并审阅 Alembic 迁移，确认仅新增 agent_runs 及其约束、索引，最后执行升级。
生成迁移文件不等于数据库已建表。已有对应迁移时不要再次生成重复版本。

当前进度唯一记录在 p7-learning-progress.md。下一步为第 2/7 步：执行记录仓储与 Service。
