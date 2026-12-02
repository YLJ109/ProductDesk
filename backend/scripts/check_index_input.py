"""验证索引正文读取，模拟数据库与文件，不调用模型。"""

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.integrations.exceptions import FileStorageError
from app.modules.knowledge.services import processing as service
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def main() -> None:
    workspace_id, job_id, version_id, document_id, base_id = [uuid4() for _ in range(5)]
    session = MagicMock()
    active = False

    @contextmanager
    def transaction():
        nonlocal active
        active = True
        try:
            yield
        finally:
            active = False

    session.begin.side_effect = transaction
    job = SimpleNamespace(type="index_document", status="running", attempt=1, document_version_id=version_id)
    version = SimpleNamespace(
        id=version_id,
        document_id=document_id,
        status="chunking",
        parsed_object_key="parsed/test/result.json",
        parser_version="mineru-vlm-v1",
    )
    document = SimpleNamespace(id=document_id, knowledge_base_id=base_id, filename="manual.pdf")
    parsed = ParsedDocument(parser_version=version.parser_version, blocks=[ParsedBlock(text="# 上传\n选择文件上传。")])

    def read(key):
        assert not active, "读取文件时数据库事务应已结束"
        assert key == version.parsed_object_key
        return parsed.model_dump_json().encode()

    def load():
        return service.load_index_job_input(session, workspace_id=workspace_id, job_id=job_id, attempt=1)

    with patch.object(service.job_repository, "get_job_by_id", return_value=job):
        with patch.object(service.document_repository, "get_document_version", return_value=version):
            with patch.object(service.document_repository, "get_document_by_id", return_value=document):
                with patch.object(service.storage, "read_parsed_content", side_effect=read) as reader:
                    source = load()
                    assert source.version_id == version_id and source.document_id == document_id
                    assert source.knowledge_base_id == base_id and source.content == parsed
                    assert source.content_format == "markdown", "PDF 解析正文应按 Markdown 切分"
                    print("通过：读取解析正文和来源信息，文件读取位于事务外")
                    for filename, expected in [("test.TXT", "text"), ("test.md", "markdown")]:
                        document.filename = filename
                        assert load().content_format == expected
                    print("通过：TXT 和 Markdown 格式选择")
                    for field, value in [("attempt", 2), ("status", "failed"), ("type", "parse_document")]:
                        old = getattr(job, field)
                        setattr(job, field, value)
                        reader.reset_mock()
                        assert load() is None
                        reader.assert_not_called()
                        setattr(job, field, old)
                    print("通过：旧轮次、结束任务和错误类型不会读取文件")
                    reader.side_effect = None
                    for data in [b"invalid json", b'{"parser_version":"other","blocks":[{"text":"text"}]}']:
                        reader.return_value = data
                        try:
                            load()
                        except FileStorageError:
                            pass
                        else:
                            raise AssertionError("损坏或版本不符的解析产物应被拒绝")
                    print("通过：损坏产物和解析器版本不符被拒绝")


if __name__ == "__main__":
    main()
