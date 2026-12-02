# Interface context: ProductDesk

## Platform

web

## Users and jobs

- Primary: 企业客服与售后支持，查找产品资料、核对回答、处理工单。
- Job: 在当前有权限的空间中完成资料检索和工单协作，状态以服务端结果为准。
- Secondary: 资料管理员维护知识库和成员。

## Purpose and positioning

- Purpose: 企业产品知识问答与售后协同。
- Positioning: 回答引用可回查生效资料，审批与正式工单保留授权及版本边界。

## Surfaces

- /support: operate - Ask questions and confirm ticket drafts
- /w/example/products: operate - Browse products and linked material
- /w/example/knowledge: operate - Maintain knowledge bases and documents
- /w/example/tickets: operate - Read issues and process tickets
- /w/example/manage/members: operate - Manage members and invitations
- /me: operate - Manage account and workspace access

## Voice and terms

- Voice: 简短、中文、明确当前状态；失败时提供具体恢复入口。
- Terms: 工作空间、知识库、关联资料、售后工单。
- Numbers: 日期 zh-CN，容量 B/KB/MB，版本与数量来自服务端。

## Evidence on hand

- Components: frontend/src/components
- Tokens: frontend/src/styles/base.css
- Screenshots: backend/test-artifacts/frontend-completion
- Testimonials: none, do not invent

## Principles

- 权限与版本校验继续由后端执行。
- 同类控件只维护一套公共外观。
- 来源和进度仅展示真实响应。

## Brand commitments

- AppIcon 为唯一图标家族，public/productdesk-mark.svg 为品牌标记。
- 用户选定浅色紧凑工作界面，桌面紧凑、手机按触控及纵向列表适配。

## Constraints

- Accessibility: 目标 WCAG AA 对比度，保留键盘焦点；不宣称完整认证。
- Locales: zh-CN，支持长中文与英文名称。
- Browsers and devices: 现有 Edge 桌面，1024/1280/1440/1672px 按页面适用检查。

## Visual system

### Palette roles

- surface: #ffffff
- text: #1e293b
- text-muted: #607086
- action: #2563eb
- action-text: #ffffff

### Type roles

- body: Segoe UI, 14px/1.6, 400（用户选定紧凑操作界面，接受工具的 16px 默认建议提示）
- heading: Segoe UI, 18px/1.5, 600

### Spacing scale

- steps: 4, 8, 12, 16, 20, 24, 32

### Radius

- control: 6px
- container: 6px

### Elevation

- resting: none, 1px border
- raised: 弹窗和弹出菜单使用已有公共阴影

### Layout

- 聊天为历史与正文两栏，引用在回答中；管理列表分页位于内容区底部。

### Components

- button: base.css 管理语义色和尺寸，业务组件仅排列位置。
- field: forms.css 管理标签间距与表单反馈，错误靠近对应操作。

### Motion

- durations: 150ms
- easing: ease
- reduced motion: 停用过渡与动画

### Named rules

- **The Server State Rule.** 展示服务端实际状态，操作未确认时保留恢复入口。

### Refusals

- emoji-icon
- removed-focus-ring
- gradient-text

## Binding implementation rules

- docs/frontend-constraints.md 为用户反馈汇总及强制执行入口，AGENTS.md 已绑定。
- /platform/models: operate - Configure the default conversation model and verify credentials without exposing secrets
- /w/example/usage: operate - Read real workspace model usage and unknown coverage
- 公共顶部提供页名；内容区不重复页面标题。基础组件同一外观，按业务职责使用不同布局。
