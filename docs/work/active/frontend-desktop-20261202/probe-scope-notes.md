# 探针范围与执行说明

## impact-analysis

{
  "scope": "最终候选桌面前端：base/forms/tables 公共样式，Products/KnowledgeBases/Documents/WorkspaceManage/Tickets/Conversations 管理与聊天页，ProductTable/WorkspaceMembersPanel/AppDialog/ResourceActions；相关 UI 模拟脚本。auth 与富文本内部样式不在本轮修改范围。",
  "evidence": [
    "ConversationsView 调用 ChatPanel，后者调用 conversations/agent API；当前分工分别为范围/历史/导航与消息/流/审批，接口权限与版本字段保留。",
    "公共 base/forms/tables 影响多个管理列表；分页高度链与 overflow 位于 tables.css；未见样式调整要求 HTTP/数据库 schema/环境变量兼容迁移。",
    "check_management_ui 静态保留 CSRF/工单版本断言，check_approval_ui 保留 draft_version/409 断言，check_reference_layout_ui 保留来源版本/403 检查。",
    "列表/详情请求序号与空间快照比较可抑制迟到响应；WorkspaceManage 详情请求序号、卸载失效和邀请状态切换保持可见数据对应当前范围。",
    "2026-12-02 修复后复审：retryTarget 路径已替换依赖 retryDetailId 的二选一；初始化 catch 的 initialize 目标不会误入列表重试。"
  ],
  "suggestions": [
    "存量控件尺寸局部覆盖可收敛：ConversationsView 新建/搜索/下拉/产品取消范围；管理页硬编码反馈色值可统一。",
    "ConversationsView 与 ChatPanel 已有清楚职责边界，只有在存在共享行为和可验证收益时再拆分，避免为降低行数增加中间层。"
  ],
  "limitations": [
    "只读检查，不运行构建/测试；规范全检等待主执行器。",
    "没有修改 API 字段、数据库 schema、配置环境键或公开序列化格式。",
    "移动端、auth 与富文本内部样式按本轮范围排除；性能无实测数据，不声称达标。"
  ]
}

## repo-guard

{
  "scope": "最终候选桌面前端：base/forms/tables 公共样式，Products/KnowledgeBases/Documents/WorkspaceManage/Tickets/Conversations 管理与聊天页，ProductTable/WorkspaceMembersPanel/AppDialog/ResourceActions；相关 UI 模拟脚本。auth 与富文本内部样式不在本轮修改范围。",
  "rules": [
    "references/rules/baseline-java.md",
    "references/rules/security.md",
    "references/rules/testing-engineering.md"
  ],
  "evidence": [
    "CODE_REVIEW_RULES_DIR 未设置，项目 .code-review/rules 不存在，使用技能内置默认包。",
    "Git Bash rule-grep frontend/src 全部 .ts/.vue 完成 exit 0；v-model 的 password 命中不是凭证；Markdown 输出分别由 html:false 或 DOMPurify 白名单控制，未把受控渲染判为 XSS。",
    "HTTP 非安全方法 CSRF 拦截器存在；SSE 显式 X-CSRF-Token；确认审批保留 draft_version；来源读取保留 workspace/base/parent/version。",
    "最终十个修改 Vue 文件 rule-grep 复跑 exit 0、0 命中；样式唯一入口和前端 CSRF/权限/版本调用契约再次语义核对。",
    "最终 retryTarget 修复复审未新增权限/版本契约风险，初始化仍从服务端读取当前用户与角色上下文。"
  ],
  "limitations": [
    "只读审查，没有执行测试；五组浏览器通过属于主执行器提供证据，非本探针运行。",
    "未审查真实后端权限/数据库/部署、auth 或富文本内部实现；移动端明确忽略。"
  ]
}