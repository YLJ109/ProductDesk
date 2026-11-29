# 代码风格与命名

适用后端应用、测试、迁移及前端源码。后端使用 Ruff，前端使用 Prettier，目标行宽均为 120；能在行宽内表达的短语句保持单行，长语句按参数、字段或条件换行。中文注释较长时移到上一行，不强行压缩代码。

## 名称

- Python 函数和变量使用 snake_case，类使用 PascalCase，常量使用 UPPER_SNAKE_CASE。TypeScript 内部变量与函数使用 camelCase，类型和 Vue 组件使用 PascalCase。
- 接口字段沿用后端 snake_case，避免前端为同一字段额外维护另一套名称。数据库及接口字段改名必须同步迁移、调用方和测试。
- workspace 为工作空间，knowledge_base 为知识库，document 为文档，document_version 为文档版本，job 为后台任务，attempt 为执行轮次。
- 单条查询用 get，列表用 list，数量用 count，创建用 create，权限校验用 require。返回布尔值的状态更新允许使用动作名，须说明 True/False 的含义。
- 编号用 *_id，编号集合用 *_ids；时间点用 *_at，时长用 *_seconds，文件大小用 *_bytes。object_key 是相对存储标识，不是绝对路径或下载地址。
- 数据库操作使用 session、statement；异常变量使用 exc；避免用 session 指代查询语句、用 documents 指代只有编号的查询结果。

## 注释

- 模型、请求响应类型和配置字段补简短中文含义；单位、起始值、允许为空的含义及受限取值需要说明。
- 函数文档字符串说明职责、重要前提和事务归属。复杂分支说明原因；简单赋值不重复逐字翻译。
- 关键校验及状态转换说明约束。解析完成不等于向量就绪或发布，不使用含义模糊的“完成”。
- 不写“新增、修改、上一轮”等聊天式注释，不为格式统一擅自更改业务含义。

## 检查

后端在 backend 目录运行 `uv run ruff check app tests migrations` 和 `uv run ruff format --check app tests migrations`。
前端在 frontend 目录运行 `npm run format:check` 和 `npm run build`。
格式工具只能保证排版；字段含义、命名和事务约束仍需代码审查。
