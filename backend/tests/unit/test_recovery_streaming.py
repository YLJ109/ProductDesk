"""恢复文件逐个处理，不允许退回整文件读内存。"""

import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

import scripts.check_backup_restore as recovery
from scripts import check_restored_vectors
from scripts.check_backup_restore import archive_hashes, write_corpus_archive


def test_archive_uses_streaming_and_preserves_exact_bytes(tmp_path, monkeypatch):
    source = tmp_path / "original.bin"
    block = bytes(range(256)) * 4096
    with source.open("wb") as stream:
        for _ in range(3):
            stream.write(block)
    expected = hashlib.sha256(block * 3).hexdigest()

    def forbid_read_bytes(self):
        raise AssertionError("不得整文件读入内存")

    monkeypatch.setattr(Path, "read_bytes", forbid_read_bytes)
    archive = tmp_path / "files.tar.gz"
    assert write_corpus_archive({"corpus/original": source}, archive) == {"corpus/original": expected}
    assert archive_hashes(archive) == {"corpus/original": expected}


def test_archive_rejects_source_changed_during_copy(tmp_path, monkeypatch):
    source = tmp_path / "original"
    source.write_text("before", encoding="utf-8")
    original = recovery.tarfile.TarFile.add

    def changed(archive, name, **options):
        original(archive, name, **options)
        source.write_text("changed after copy", encoding="utf-8")

    monkeypatch.setattr(recovery.tarfile.TarFile, "add", changed)
    with pytest.raises(ValueError, match="源文件已变化"):
        write_corpus_archive({"corpus/original": source}, tmp_path / "files.tar.gz")


@pytest.mark.parametrize("records", [[], [{"content": "x"}] * 201, [{"content": "x" * (1024 * 1024 + 1)}]])
def test_vector_rebuild_limits_run_before_any_external_client(records, monkeypatch):
    client = Mock(side_effect=AssertionError("不能创建外部客户端"))
    monkeypatch.setattr(check_restored_vectors, "MilvusClient", client)
    with pytest.raises(ValueError, match="1至200"):
        check_restored_vectors.check_vectors(records)
    client.assert_not_called()


def test_vector_failure_restores_config_and_cleans_only_owned_database(monkeypatch):
    settings = SimpleNamespace(
        milvus_database="business",
        milvus_uri="http://example.invalid",
        milvus_token=SimpleNamespace(get_secret_value=lambda: ""),
        embedding_provider="bailian",
        chunk_size=1000,
        chunk_overlap=100,
    )
    client = Mock()
    client.list_collections.return_value = ["owned_collection"]
    client.list_databases.return_value = ["business", "default"]
    store = SimpleNamespace(client=Mock())
    monkeypatch.setattr(check_restored_vectors, "get_settings", lambda: settings)
    monkeypatch.setattr(check_restored_vectors, "MilvusClient", lambda **_: client)
    monkeypatch.setattr(check_restored_vectors, "create_bailian_embeddings", lambda: object())
    monkeypatch.setattr(check_restored_vectors, "create_vector_store", lambda *_: store)
    monkeypatch.setattr(check_restored_vectors, "add_document_chunks", Mock(side_effect=RuntimeError("index failed")))
    record = {"content": "只读恢复测试", **{key: str(uuid4()) for key in ("parent_id", "version_id", "document_id")}}
    with pytest.raises(RuntimeError, match="index failed"):
        check_restored_vectors.check_vectors([record])
    owned = client.create_database.call_args.args[0]
    assert owned.startswith("recovery_") and owned not in {"business", "default"}
    assert settings.milvus_database == "business"
    client.drop_database.assert_called_once_with(owned)
    client.drop_collection.assert_called_once_with("owned_collection")
    store.client.close.assert_called_once()
    client.close.assert_called_once()
