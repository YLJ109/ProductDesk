"""验证索引 Worker 入口和配置选择，模拟外部连接，不发送真实队列消息。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge import dispatch, tasks
from app.modules.rag import vector_store


class IndexStoreTests(unittest.TestCase):
    def test_provider_and_collection_separation(self):
        settings = SimpleNamespace(
            embedding_provider="bailian",
            embedding_model="model-a",
            embedding_dimensions=1024,
            embedding_api_base="https://example.com/v1",
            ollama_embedding_model="local-model",
            ollama_embedding_dimensions=768,
            ollama_api_base="http://localhost:11434/v1",
            milvus_collection_prefix="test_chunks",
        )
        with (
            patch.object(vector_store, "get_settings", return_value=settings),
            patch.object(vector_store, "create_bailian_embeddings", return_value="cloud") as cloud,
            patch.object(vector_store, "create_ollama_embeddings", return_value="local") as local,
            patch.object(vector_store, "create_vector_store", return_value="store") as create,
        ):
            self.assertEqual(vector_store.create_index_store(), "store")
            first = create.call_args.args[1]
            self.assertEqual(create.call_args.args[0], "cloud")
            local.assert_not_called()
            vector_store.create_index_store()
            self.assertEqual(create.call_args.args[1], first)
            for field, value in (
                ("embedding_model", "model-b"),
                ("embedding_dimensions", 512),
                ("embedding_api_base", "https://other.example/v1"),
            ):
                old = getattr(settings, field)
                setattr(settings, field, value)
                vector_store.create_index_store()
                self.assertNotEqual(create.call_args.args[1], first)
                setattr(settings, field, old)
            cloud.reset_mock()
            settings.embedding_provider = "ollama"
            vector_store.create_index_store()
            cloud.assert_not_called()
            local.assert_called_once()
            self.assertEqual(create.call_args.args[0], "local")
            self.assertNotEqual(create.call_args.args[1], first)


class IndexWorkerTests(unittest.TestCase):
    def test_registration(self):
        self.assertEqual(tasks.index_document_task.name, "knowledge.index_document")

    def test_success_and_failure_close_connection(self):
        workspace_id, job_id = uuid4(), uuid4()
        for error in (None, RuntimeError("索引失败")):
            with self.subTest(error=error):
                store, session = MagicMock(), MagicMock()
                with (
                    patch.object(tasks, "create_index_store", return_value=store),
                    patch.object(tasks, "SessionLocal") as factory,
                    patch.object(tasks, "run_index_job", return_value=True, side_effect=error) as run,
                ):
                    factory.return_value.__enter__.return_value = session
                    if error is None:
                        tasks.index_document_task.run(str(workspace_id), str(job_id))
                    else:
                        with self.assertRaisesRegex(RuntimeError, "索引失败"):
                            tasks.index_document_task.run(str(workspace_id), str(job_id))
                    run.assert_called_once_with(session, store, workspace_id=workspace_id, job_id=job_id)
                    store.client.close.assert_called_once()
                    factory.return_value.__exit__.assert_called_once()

    def test_invalid_id_does_not_connect(self):
        with patch.object(tasks, "create_index_store") as create:
            with self.assertRaises(ValueError):
                tasks.index_document_task.run("invalid", str(uuid4()))
            create.assert_not_called()

    def test_client_creation_failure_does_not_start_job(self):
        with (
            patch.object(tasks, "create_index_store", side_effect=RuntimeError("连接失败")),
            patch.object(tasks, "run_index_job") as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "连接失败"):
                tasks.index_document_task.run(str(uuid4()), str(uuid4()))
            run.assert_not_called()

    def test_dispatch_uses_registered_name_and_serializable_ids(self):
        workspace_id, job_id = uuid4(), uuid4()
        with patch.object(dispatch.celery_app, "send_task") as send:
            dispatch.enqueue_index_job(workspace_id=workspace_id, job_id=job_id)
            send.assert_called_once_with(
                "knowledge.index_document",
                kwargs={"workspace_id": str(workspace_id), "job_id": str(job_id)},
                retry=False,
            )
            send.side_effect = RuntimeError("队列不可用")
            with self.assertRaisesRegex(RuntimeError, "队列不可用"):
                dispatch.enqueue_index_job(workspace_id=workspace_id, job_id=job_id)


if __name__ == "__main__":
    required = (
        (vector_store, "create_index_store", "backend/app/modules/rag/vector_store.py"),
        (tasks, "index_document_task", "backend/app/modules/knowledge/tasks.py"),
        (dispatch, "enqueue_index_job", "backend/app/modules/knowledge/dispatch.py"),
    )
    missing = [f"{path}：缺少 {name}" for module, name, path in required if not hasattr(module, name)]
    if missing:
        raise SystemExit("请先保存以下函数及对应导入：\n" + "\n".join(missing))
    unittest.main(verbosity=2)
