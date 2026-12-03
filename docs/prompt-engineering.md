# 提示词工程与维护

## 唯一入口与职责

提示词正文统一保存在 backend/app/prompts.toml，按稳定名称区分 RAG 回答、检索改写、意图分类、闲聊、综合助手、产品/知识/售后分支、产品范围、工具说明和连接探测。backend/app/core/prompts.py 使用 Python 标准库 tomllib 只读加载，校验版本及非空文本；不引入模板执行器、任意文件路径或数据库编辑入口。

业务代码只引用 get_prompt(name)，不维护另一个提示词副本。动态用户问题与资料仍通过 LangChain 的消息模板传递，使用限定的 question/context 占位符；身份、权限、版本、幂等与正式建单条件继续由代码和数据库保证，不能靠提示词授权。工具输入 schema 的字段约束与结构化返回仍在代码中，供运行时验证。

## 版本与发布

- version 是本次提示词集合版本；变更正文时同步更新。一次进程启动固定一份目录，不热更新生成中的回答。更新后正常部署/重新加载。
- 提示词与源码一起版本管理和回滚；禁止嵌入密钥、客户隐私、真实工单正文或账号身份。
- 修改前明确目标和反例：无资料不得编造；历史不可冒充本次来源；售后草稿不等于正式建单；工具不得被用户文本绕过。优先保持旧行为，优化质量需另列真实模型评估。
- 验证：check_prompt_catalog、check_answer_history、check_query_rewrite、check_code_quality。离线模板与模拟回归不能证明真实模型效果，供应商/本地能力需单独验证。

## 外部依据

参考 [AWS 提示词生命周期](https://docs.aws.amazon.com/prescriptive-guidance/latest/gen-ai-lifecycle-operational-excellence/dev-experimenting-prompt-lifecycle.html) 的集中目录、版本、评估和审查做法。当前采用本项目能够维护的版本文件，不引入外部提示词平台。尚未实现提示词 A/B 测试、在线编辑和逐调用版本归因，不把集中存放描述为这些能力已完成。


## 2026-12-03 证据摘录保护

目录版本2026-12-03.3新增grounded_output_contract。RAG用SystemMessage传递固定正文，JSON花括号不参与模板变量解释；Agent知识分支复用同一约束。模型仅选择摘录，程序校验number/content归属、恢复完整输入段落、拒绝错来源与格式不合规。标题不是正文来源，正文内编号不能改变结构化边界。原始JSON在校验前不发送给用户，因此知识正文延后至验证完成，产品与闲聊仍流式。提示词约束、程序保护和独立语义审核是不同层次，后者仍待完成。结果与边界见p9-closeout.md。
