"""知识库工具验证；模拟检索服务，不连接数据库、Milvus 或模型。"""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from pydantic import ValidationError

from app.modules.agent import tools
from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError


class KnowledgeToolTests(unittest.TestCase):
    def setUp(self):
        self.workspace, self.user, self.base = uuid4(), uuid4(), uuid4()
        self.factory_patch = patch.object(tools, "SessionLocal")
        self.factory = self.factory_patch.start()
        self.addCleanup(self.factory_patch.stop)
        self.search_patch = patch.object(tools.retrieval_service, "search_parent_chunks", return_value=[])
        self.search = self.search_patch.start()
        self.addCleanup(self.search_patch.stop)
        available = tools.create_knowledge_tools(
            workspace_id=self.workspace, user_id=self.user, knowledge_base_id=self.base
        )
        self.tool = next(item for item in available if item.name == "search_knowledge")

    def test_schema_hides_scope(self):
        schema = self.tool.get_input_schema().model_json_schema()
        self.assertEqual(set(schema["properties"]), {"query", "top_k"})
        self.assertFalse(schema["additionalProperties"])

    def test_query_and_authenticated_scope(self):
        result = self.invoke({"query": "  E02 怎么处理？  "})
        self.assertEqual(result.content, "没有找到相关资料。")
        self.assertEqual(result.artifact, {"sources": []})
        self.search.assert_called_once_with(
            self.factory.return_value.__enter__.return_value,
            workspace_id=self.workspace,
            knowledge_base_id=self.base,
            user_id=self.user,
            query="E02 怎么处理？",
            top_k=5,
        )

    def test_invalid_input(self):
        cases = [
            {"query": " "},
            {"query": "x" * 2001},
            {"query": "E02", "top_k": 0},
            {"query": "E02", "top_k": 11},
            {"query": "E02", "knowledge_base_id": str(uuid4())},
        ]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                self.tool.invoke(value)
        self.factory.assert_not_called()
        self.search.assert_not_called()

    def test_sources_are_json_serializable(self):
        parent = SimpleNamespace(id=uuid4(), version_id=uuid4(), title="处理步骤", content="先断电检查仓盖。")
        self.search.return_value = [parent]
        result = self.invoke({"query": "E02"})
        encoded, _ = json.JSONDecoder().raw_decode(result.content)
        self.assertEqual(encoded["sources"][0]["number"], 1)
        self.assertEqual(encoded["sources"][0]["title"], "处理步骤")
        self.assertEqual(encoded["sources"][0]["content"], "先断电检查仓盖。")
        self.assertEqual(
            result.artifact["sources"],
            [
                {
                    "id": str(parent.id),
                    "version_id": str(parent.version_id),
                    "number": 1,
                    "title": parent.title,
                    "content": parent.content,
                }
            ],
        )

    def test_model_can_read_evidence_id_for_ticket(self):
        parent = SimpleNamespace(id=uuid4(), version_id=uuid4(), title="处理步骤", content="先断电检查仓盖。")
        self.search.return_value = [parent]
        result = self.invoke({"query": "E02"})
        self.assertIn(str(parent.id), result.content, "父片段编号不能只放 artifact，模型保存草稿需要读取它")

    def invoke(self, args):
        return self.tool.invoke({"type": "tool_call", "name": self.tool.name, "id": "knowledge-test", "args": args})

    def test_permission_error_is_not_empty_result(self):
        self.search.side_effect = KnowledgeBaseNotFoundError("不可访问")
        with self.assertRaises(KnowledgeBaseNotFoundError):
            self.tool.invoke({"query": "E02"})
        self.factory.return_value.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
