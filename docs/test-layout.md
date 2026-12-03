# 测试入口与职责（2026-12-03）

默认 `python -m pytest -q` 只发现 `tests/unit`，不读取真实服务。真实 SQL/Redis：`python -m pytest tests/integration --integration -q`。浏览器：显式运行 `python -m scripts.check_frontend_states_ui` 与 `python -m tests.ui.check_select`。

本轮迁移前后均收集455项；规范化文件路径后节点差集见本批整改记录。新回归在迁移完成后另行增加。历史进度中的 `scripts.check_*` 命令保留当时证据，当前离线入口如下。真实服务演练、数据维护和评测CLI仍在scripts，不自动全目录收集。

| 当前模块（支持 `python -m`） | 职责 |
|---|---|
| `tests.unit.legacy.check_agent_approval` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_approval_api` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_business_graph` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_entrypoints` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_maintenance` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_model_budget` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_sources` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_agent_stream` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_answer_history` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_api` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_finish` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_history` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_recovery` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_service` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_stream` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_conversation_turn` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_document_list_service` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_document_preview_service` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_document_recovery` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_document_versions_service` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_health` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_history_drafts` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_history_sources` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_index_runner` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_knowledge_answer` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_knowledge_answer_api` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_knowledge_search_api` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_knowledge_stream` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_knowledge_tools` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_management_api` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_message_approval` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_model_usage` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_p1_p4_repairs` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_parse_expiry` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_parse_expiry_scan` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_parse_expiry_schedule` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_parse_heartbeat` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_parse_redispatch` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_parse_runner` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_product_search` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_product_tools` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_prompt_catalog` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_query_rewrite` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_rag_answer` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_read_parsed_content` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_refactor_boundaries` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_text_parser` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_ticket_api` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_ticket_confirmation` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_ticket_draft` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_ticket_draft_service` | 从旧 scripts/tests 根目录迁移的离线回归 |
| `tests.unit.legacy.check_workspace_audit` | 从旧 scripts/tests 根目录迁移的离线回归 |
