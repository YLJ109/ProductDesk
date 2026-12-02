"""Agent 来源编号与预算检查，不连接数据库或模型。"""

import unittest
from uuid import uuid4

from pydantic import ValidationError

from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseSearchHit
from app.modules.knowledge.services.retrieval import SourceCollector


class AgentSourceTests(unittest.TestCase):
    def source(self, content="正文"):
        return dict(id=str(uuid4()), version_id=str(uuid4()), title="来源标题", content=content)

    def collect(self, values, sources, budget=100):
        collector = SourceCollector(budget)
        collector.collect([KnowledgeBaseSearchHit.model_validate(source) for source in sources])
        result = collector.collect([KnowledgeBaseSearchHit.model_validate(value) for value in values])
        sources[:] = list(collector._sources.values())
        return result

    def test_stable_numbering_across_calls(self):
        sources = []
        first, second = self.source(), self.source()
        self.assertEqual(self.collect([first], sources)[0].number, 1)
        selected = self.collect([second, first], sources)
        self.assertEqual([item.number for item in selected], [2, 1])
        self.assertEqual(len(sources), 2)

    def test_duplicates_do_not_consume_budget(self):
        sources = []
        value = self.source("12345")
        self.collect([value, value], sources, budget=5)
        self.assertEqual(len(sources), 1)
        self.assertEqual(self.collect([value], sources, budget=5)[0].content, "12345")

    def test_total_budget_applies_across_calls(self):
        sources = []
        self.collect([self.source("123456")], sources, budget=8)
        self.collect([self.source("abcdef")], sources, budget=8)
        self.assertEqual([item.content for item in sources], ["123456", "ab"])
        self.assertEqual(self.collect([self.source()], sources, budget=8), [])

    def test_invalid_tool_payload_rejected(self):
        with self.assertRaises(ValidationError):
            self.collect([{"id": "invalid"}], [])

    def test_ticket_tool_has_real_save_import(self):
        from app.modules.agent import tools
        from app.modules.tickets.services.draft import save_ticket_draft

        self.assertIs(tools.save_ticket_draft, save_ticket_draft)


if __name__ == "__main__":
    unittest.main(verbosity=2)
