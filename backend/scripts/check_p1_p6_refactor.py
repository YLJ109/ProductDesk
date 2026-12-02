"""P1—P6 重构回归入口；默认离线，可显式追加隔离数据库验收。"""

import argparse
import runpy
import unittest

OFFLINE_TESTS = (
    "scripts.check_refactor_boundaries",
    "scripts.check_product_search",
    "scripts.check_product_tools",
    "tests.check_p1_p4_repairs",
    "tests.check_parse_heartbeat",
    "tests.check_parse_expiry",
    "tests.check_parse_expiry_scan",
    "tests.check_parse_expiry_schedule",
    "tests.check_parse_redispatch",
    "tests.check_document_list_service",
    "tests.check_document_preview_service",
    "tests.check_document_versions_service",
    "tests.check_parse_runner",
    "tests.check_text_parser",
    "tests.check_read_parsed_content",
    "scripts.check_index_runner",
    "scripts.check_document_recovery",
    "scripts.check_rag_answer",
    "scripts.check_answer_history",
    "scripts.check_query_rewrite",
    "scripts.check_knowledge_answer",
    "scripts.check_knowledge_answer_api",
    "scripts.check_knowledge_stream",
    "scripts.check_knowledge_search_api",
    "scripts.check_knowledge_tools",
    "scripts.check_agent_business_graph",
    "scripts.check_agent_model_budget",
    "scripts.check_agent_stream",
    "scripts.check_agent_sources",
    "scripts.check_agent_approval_api",
    "scripts.check_ticket_draft",
    "scripts.check_ticket_draft_service",
    "scripts.check_ticket_confirmation",
    "scripts.check_ticket_api",
    "scripts.check_conversation_service",
    "scripts.check_conversation_turn",
    "scripts.check_conversation_finish",
    "scripts.check_conversation_history",
    "scripts.check_conversation_recovery",
    "scripts.check_conversation_api",
    "scripts.check_conversation_stream",
    "scripts.check_history_drafts",
    "scripts.check_history_sources",
)
DATABASE_TESTS = (
    "tests.check_product_workspace_api",
    "tests.check_product_acceptance",
    "tests.check_auth_refactor",
    "tests.check_workspace_service",
    "tests.check_workspace_permissions",
    "tests.check_workspace_role_api",
    "tests.check_workspace_remove_api",
    "tests.check_invitation_accept",
    "tests.check_invitation_service",
    "tests.check_invitation_send_api",
    "tests.check_parse_expiry_database",
    "scripts.check_knowledge_pipeline",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", action="store_true", help="追加真实 PostgreSQL/Redis 回归，测试数据回滚或清理")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromNames(OFFLINE_TESTS)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    for name in (
        "scripts.check_parent_child_chunks",
        "scripts.check_parent_search",
        "scripts.check_index_input",
        "scripts.check_index_failure",
    ):
        runpy.run_module(name, run_name="__main__")
    if args.database:
        # 独立进程避免测试入口修改全局依赖覆盖或 sys.argv 影响下一组。
        import subprocess
        import sys

        for name in DATABASE_TESTS:
            print(f"真实依赖检查：{name}", flush=True)
            subprocess.run([sys.executable, "-X", "utf8", "-m", name], check=True)
    print(f"通过：{result.testsRun} 项离线测试；真实云端模型、Worker进程中断和移动真机仍需另验")


if __name__ == "__main__":
    main()
