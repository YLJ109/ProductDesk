"""知识库本地回归入口，不连接数据库、Redis、Milvus 或云端模型。"""

import runpy
import unittest

TEST_MODULES = (
    "tests.unit.legacy.check_document_list_service",
    "tests.unit.legacy.check_document_preview_service",
    "tests.unit.legacy.check_document_versions_service",
    "tests.unit.legacy.check_parse_runner",
    "tests.unit.legacy.check_text_parser",
    "tests.unit.legacy.check_read_parsed_content",
    "tests.unit.legacy.check_index_runner",
)
CHECK_MODULES = (
    "scripts.check_parent_child_chunks",
    "scripts.check_parent_search",
    "scripts.check_index_input",
    "scripts.check_index_failure",
)


def main() -> None:
    suite = unittest.defaultTestLoader.loadTestsFromNames(TEST_MODULES)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    for module in CHECK_MODULES:
        print(f"\n检查：{module}", flush=True)
        runpy.run_module(module, run_name="__main__")
    print("\n知识库本地回归通过；真实数据库、队列与向量库需另行验收。")


if __name__ == "__main__":
    main()
