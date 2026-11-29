# 当前前后端目录

根据本地文件生成。省略缓存、依赖、构建产物和 Python 包标记；storage、tests、migrations、scripts、public 仅展示目录。agent 目前仅有包标记，尚未实现业务。

```text
backend/
├── app/
│   ├── api/
│   │   ├── health.py
│   │   └── router.py
│   ├── common/
│   │   ├── exceptions/
│   │   │   └── base.py
│   │   ├── utils/
│   │   │   ├── human_challenge.py
│   │   │   ├── paths.py
│   │   │   ├── security.py
│   │   │   └── upload_validation.py
│   │   └── web/
│   │       ├── cookies.py
│   │       ├── dependencies.py
│   │       └── exception_handlers.py
│   ├── core/
│   │   ├── config.py
│   │   ├── logging.py
│   │   └── redis_client.py
│   ├── db/
│   │   ├── base.py
│   │   ├── model_registry.py
│   │   └── session.py
│   ├── integrations/
│   │   ├── email.py
│   │   ├── exceptions.py
│   │   └── storage.py
│   ├── jobs/
│   │   ├── celery_app.py
│   │   └── worker.py
│   ├── modules/
│   │   ├── agent/
│   │   ├── auth/
│   │   │   ├── api/
│   │   │   │   ├── challenge.py
│   │   │   │   ├── login.py
│   │   │   │   ├── password.py
│   │   │   │   ├── router.py
│   │   │   │   └── session.py
│   │   │   ├── models/
│   │   │   │   └── user.py
│   │   │   ├── repositories/
│   │   │   │   ├── challenges.py
│   │   │   │   ├── codes.py
│   │   │   │   ├── passwords.py
│   │   │   │   ├── sessions.py
│   │   │   │   └── user.py
│   │   │   ├── schemas/
│   │   │   │   └── auth.py
│   │   │   ├── services/
│   │   │   │   ├── challenge.py
│   │   │   │   ├── codes.py
│   │   │   │   ├── login.py
│   │   │   │   ├── password.py
│   │   │   │   └── session.py
│   │   │   └── exceptions.py
│   │   ├── knowledge/
│   │   │   ├── api/
│   │   │   │   ├── documents.py
│   │   │   │   ├── jobs.py
│   │   │   │   └── knowledge_bases.py
│   │   │   ├── models/
│   │   │   │   ├── document.py
│   │   │   │   ├── document_version.py
│   │   │   │   ├── job.py
│   │   │   │   └── knowledge_base.py
│   │   │   ├── repositories/
│   │   │   │   ├── document.py
│   │   │   │   ├── job.py
│   │   │   │   └── knowledge_base.py
│   │   │   ├── schemas/
│   │   │   │   ├── document.py
│   │   │   │   ├── job.py
│   │   │   │   └── knowledge_base.py
│   │   │   ├── services/
│   │   │   │   ├── document.py
│   │   │   │   ├── job.py
│   │   │   │   ├── knowledge_base.py
│   │   │   │   └── processing.py
│   │   │   ├── exceptions.py
│   │   │   └── tasks.py
│   │   ├── products/
│   │   │   ├── api/
│   │   │   │   └── products.py
│   │   │   ├── models/
│   │   │   │   └── product.py
│   │   │   ├── repositories/
│   │   │   │   └── product.py
│   │   │   ├── schemas/
│   │   │   │   └── product.py
│   │   │   ├── services/
│   │   │   │   └── product.py
│   │   │   └── exceptions.py
│   │   ├── rag/
│   │   │   ├── exceptions.py
│   │   │   ├── schemas.py
│   │   │   ├── parser.py
│   │   │   ├── mineru_client.py
│   │   │   ├── chunker.py
│   │   │   └── embeddings.py
│   │   └── workspaces/
│   │       ├── api/
│   │       │   ├── invitations.py
│   │       │   └── workspaces.py
│   │       ├── models/
│   │       │   ├── invitation.py
│   │       │   ├── membership.py
│   │       │   └── workspace.py
│   │       ├── repositories/
│   │       │   ├── invitation.py
│   │       │   └── workspace.py
│   │       ├── schemas/
│   │       │   ├── invitation.py
│   │       │   └── workspace.py
│   │       ├── services/
│   │       │   ├── invitation.py
│   │       │   └── workspace.py
│   │       └── exceptions.py
│   └── main.py
├── migrations/
├── scripts/
├── storage/
├── tests/
├── .env
├── .env.example
├── alembic.ini
├── pyproject.toml
└── uv.lock
```

```text
frontend/
├── public/
├── src/
│   ├── api/
│   │   ├── auth.ts
│   │   ├── documents.ts
│   │   ├── http.ts
│   │   ├── invitations.ts
│   │   ├── knowledgeBases.ts
│   │   ├── products.ts
│   │   └── workspaces.ts
│   ├── assets/
│   ├── components/
│   │   ├── auth/
│   │   │   ├── AuthLayout.vue
│   │   │   ├── CodeLoginForm.vue
│   │   │   ├── PasswordLoginForm.vue
│   │   │   ├── PasswordSetupForm.vue
│   │   │   └── SliderVerification.vue
│   │   ├── common/
│   │   │   ├── AppDialog.vue
│   │   │   ├── AppIcon.vue
│   │   │   ├── AppSelect.vue
│   │   │   ├── TablePagination.vue
│   │   │   └── UserMenu.vue
│   │   ├── knowledge/
│   │   │   ├── DocumentUploadDialog.vue
│   │   │   └── KnowledgeBaseCreateDialog.vue
│   │   ├── layout/
│   │   │   ├── AppContent.vue
│   │   │   ├── AppHeader.vue
│   │   │   └── AppSidebar.vue
│   │   ├── products/
│   │   │   ├── ProductForm.vue
│   │   │   └── ProductTable.vue
│   │   └── workspaces/
│   │       ├── InviteMemberDialog.vue
│   │       ├── WorkspaceCreateForm.vue
│   │       ├── WorkspaceMembersDialog.vue
│   │       └── WorkspacePicker.vue
│   ├── composables/
│   │   ├── useCountdown.ts
│   │   └── useProducts.ts
│   ├── router/
│   │   ├── index.ts
│   │   └── routes.ts
│   ├── styles/
│   │   ├── auth.css
│   │   ├── base.css
│   │   └── tables.css
│   ├── types/
│   │   ├── auth.ts
│   │   ├── document.ts
│   │   ├── humanVerification.ts
│   │   ├── invitation.ts
│   │   ├── knowledgeBase.ts
│   │   ├── product.ts
│   │   └── workspace.ts
│   ├── utils/
│   │   ├── loginRedirect.ts
│   │   ├── password.ts
│   │   └── requestError.ts
│   ├── views/
│   │   ├── DocumentsView.vue
│   │   ├── InvitationAcceptView.vue
│   │   ├── KnowledgeBasesView.vue
│   │   ├── LoginView.vue
│   │   ├── PasswordResetView.vue
│   │   └── ProductsView.vue
│   ├── App.vue
│   └── main.ts
├── .gitignore
├── .prettierignore
├── .prettierrc.json
├── README.md
├── index.html
├── package.json
├── pnpm-lock.yaml
├── tsconfig.app.json
├── tsconfig.json
├── tsconfig.node.json
└── vite.config.ts
```
