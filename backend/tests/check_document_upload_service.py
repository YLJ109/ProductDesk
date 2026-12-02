"""文档上传业务验证：数据库外层事务回滚，文件仅写入临时目录。"""

import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from pypdf import PdfWriter
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.common.utils import upload_validation
from app.db.session import engine
from app.integrations import storage
from app.modules.auth.models.user import User
from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError, UploadTooLargeError, UploadValidationError
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories import document as repository
from app.modules.knowledge.repositories import job as job_repository
from app.modules.knowledge.services.document import upload_document
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.models.product import Product
from app.modules.workspaces.exceptions import WorkspaceNotFoundError, WorkspacePermissionError
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    users = {role: uuid4() for role in ("owner", "admin", "member", "outsider")}
    spaces = [uuid4(), uuid4()]
    bases = [uuid4(), uuid4()]
    products = [uuid4(), uuid4()]
    document_ids = []

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with TemporaryDirectory(prefix="productdesk-upload-") as temp, engine.connect() as connection:
        root = Path(temp)
        settings = SimpleNamespace(storage_root=root, max_upload_bytes=20_000, max_pdf_pages=2)
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def files():
            return {path.relative_to(root) for path in root.rglob("*") if path.is_file()}

        def count():
            with db() as session:
                documents = session.scalar(
                    select(func.count()).select_from(Document).where(Document.workspace_id.in_(spaces))
                )
                versions = session.scalar(
                    select(func.count())
                    .select_from(DocumentVersion)
                    .join(Document, DocumentVersion.document_id == Document.id)
                    .where(Document.workspace_id.in_(spaces))
                )
                jobs = session.scalar(select(func.count()).select_from(Job).where(Job.workspace_id.in_(spaces)))
                return documents, versions, jobs

        def upload(role="owner", content=b"document text", filename="manual.txt", **kwargs):
            values = dict(workspace_id=spaces[0], knowledge_base_id=bases[0], user_id=users[role])
            values.update(kwargs)
            with db() as session:
                return upload_document(session, BytesIO(content), filename=filename, **values)

        def denied(action, error, label):
            before_count, before_files = count(), files()
            try:
                action()
            except error:
                check(True, label)
            else:
                raise AssertionError(label)
            check(count() == before_count and files() == before_files, "失败后文档、版本、任务数量不变且无残留文件")

        try:
            with db() as session, session.begin():
                session.add_all(
                    [User(id=uid, email=f"upload-{uid.hex}@example.com", status="active") for uid in users.values()]
                )
                session.flush()
                session.add_all(
                    [Workspace(id=wid, name="上传测试空间", owner_id=users["owner"], status="active") for wid in spaces]
                )
                session.flush()
                session.add_all(
                    [
                        Membership(workspace_id=spaces[0], user_id=users[role], role=role, status="active")
                        for role in ("owner", "admin", "member")
                    ]
                )
                # owner 同时属于两个空间，仍不能将 B 的知识库或产品用于 A。
                session.add(Membership(workspace_id=spaces[1], user_id=users["owner"], role="owner", status="active"))
                for i in range(2):
                    session.add(
                        KnowledgeBase(id=bases[i], workspace_id=spaces[i], name="测试资料", visibility="managers")
                    )
                    session.add(
                        Product(id=products[i], workspace_id=spaces[i], sku=f"upload-{uuid4().hex}", name="测试产品")
                    )

            with (
                patch.object(storage, "get_settings", return_value=settings),
                patch.object(upload_validation, "get_settings", return_value=settings),
                patch("app.modules.knowledge.services.document.enqueue_parse_job") as enqueue,
            ):
                content = "产品安装说明".encode("utf-8")
                result = upload(content=content, filename=r"C:\fakepath\manual.txt", product_id=products[0])
                document_ids.append(result.document.id)
                enqueue.assert_called_once_with(workspace_id=spaces[0], job_id=result.job.id)
                check(True, "上传完成后发送正确的空间和任务编号")
                check(
                    result.document.filename == "manual.txt" and result.document.size_bytes == len(content),
                    "所有者上传成功，名称和实际大小正确",
                )
                check(
                    result.document.product_id == products[0] and result.document.knowledge_base_id == bases[0],
                    "文档关联本空间知识库和产品",
                )
                check(
                    result.document.active_version_id is None and result.version.status == "uploaded",
                    "初始版本未发布，状态为 uploaded",
                )
                check(result.version.document_id == result.document.id, "版本关联本次文档")
                check(
                    result.job.document_version_id == result.version.id and result.job.workspace_id == spaces[0],
                    "任务关联本次版本和空间",
                )
                check(
                    result.job.status == "queued" and result.job.progress == 0 and result.job.attempt == 0,
                    "上传创建排队任务，尚未开始执行",
                )
                with db() as session:
                    job = session.get(Job, result.job.id)
                    check(job is not None and job.document_version_id == result.version.id, "任务已写入数据库")
                    document = session.get(Document, result.document.id)
                    version = session.get(DocumentVersion, result.version.id)
                    check(document.content_hash == hashlib.sha256(content).hexdigest(), "数据库保存真实内容摘要")
                    check((root / version.object_key).read_bytes() == content, "版本指向正确的原文件")
                check("object_key" not in result.version.model_dump(), "响应不泄露存储标识")

                result = upload("admin", filename="guide.md")
                document_ids.append(result.document.id)
                check(result.document.product_id is None, "管理员可上传不关联产品的 Markdown")
                writer = PdfWriter()
                writer.add_blank_page(width=100, height=100)
                pdf = BytesIO()
                writer.write(pdf)
                result = upload(content=pdf.getvalue(), filename="guide.pdf")
                document_ids.append(result.document.id)
                check(result.version.status == "uploaded", "有效 PDF 可上传，尚未调用解析器")

                sent_count = enqueue.call_count
                denied(lambda: upload("member"), WorkspacePermissionError, "普通成员不能上传")
                denied(lambda: upload("outsider"), WorkspaceNotFoundError, "非成员不能上传")
                denied(lambda: upload(knowledge_base_id=bases[1]), KnowledgeBaseNotFoundError, "拒绝关联其他空间知识库")
                denied(lambda: upload(knowledge_base_id=uuid4()), KnowledgeBaseNotFoundError, "不存在的知识库被拒绝")
                denied(lambda: upload(product_id=products[1]), ProductNotFoundError, "拒绝关联其他空间产品")
                denied(lambda: upload(product_id=uuid4()), ProductNotFoundError, "不存在的产品被拒绝")
                denied(lambda: upload(content=b""), UploadValidationError, "空文件被拒绝")
                denied(lambda: upload(filename="program.exe"), UploadValidationError, "不支持的格式被拒绝")
                denied(
                    lambda: upload(content=b"not PDF", filename="fake.pdf"), UploadValidationError, "伪装 PDF 被拒绝"
                )
                denied(lambda: upload(content=b"x" * 20_001), UploadTooLargeError, "超大文件被拒绝")

                original_save = storage.save_upload

                def save_then_revoke(source):
                    stored = original_save(source)
                    with db() as permission_session, permission_session.begin():
                        permission_session.execute(
                            update(Membership)
                            .where(Membership.workspace_id == spaces[0], Membership.user_id == users["admin"])
                            .values(role="member")
                        )
                    return stored

                try:
                    with patch.object(storage, "save_upload", side_effect=save_then_revoke):
                        denied(
                            lambda: upload("admin"), WorkspacePermissionError, "写盘期间降权后拒绝落库，清理本次文件"
                        )
                finally:
                    with db() as permission_session, permission_session.begin():
                        permission_session.execute(
                            update(Membership)
                            .where(Membership.workspace_id == spaces[0], Membership.user_id == users["admin"])
                            .values(role="admin")
                        )

                original_job = job_repository.create_parse_job

                def job_then_fail(*args, **kwargs):
                    original_job(*args, **kwargs)
                    raise RuntimeError("模拟任务写入后失败")

                with patch.object(job_repository, "create_parse_job", side_effect=job_then_fail):
                    denied(lambda: upload(), RuntimeError, "任务写入后失败，整笔事务回滚并清理原文件")

                original = repository.create_document_version

                def write_then_fail(*args, **kwargs):
                    original(*args, **kwargs)
                    raise RuntimeError("模拟版本写入后失败")

                with patch.object(repository, "create_document_version", side_effect=write_then_fail):
                    denied(lambda: upload(), RuntimeError, "版本写入后失败，文档回滚且原文件清理")
                check(enqueue.call_count == sent_count, "权限校验或数据库写入失败时不发送任务")
                enqueue.side_effect = ConnectionError("模拟队列不可用")
                result = upload(filename="queue-unavailable.txt")
                document_ids.append(result.document.id)
                check(result.job.status == "queued", "队列不可用时上传仍成功，任务保留排队状态")
                with db() as session:
                    version = session.get(DocumentVersion, result.version.id)
                    check(version is not None and (root / version.object_key).is_file(), "发送失败不删除版本或原文件")
                    check(session.get(Job, result.job.id).status == "queued", "数据库保留待补投任务")
                enqueue.side_effect = None
                with db() as session:
                    # 两张表互相引用，明确按“版本所属文档”关联。
                    statement = (
                        select(DocumentVersion.document_id)
                        .join(Document, DocumentVersion.document_id == Document.id)
                        .where(Document.workspace_id.in_(spaces))
                    )
                    ids = list(session.scalars(statement))
                    check(set(ids) == set(document_ids) and len(ids) == len(document_ids), "失败事务没有残留版本记录")
        finally:
            outer.rollback()

    with Session(engine) as session:
        for model, column, ids in (
            (Job, Job.workspace_id, spaces),
            (DocumentVersion, DocumentVersion.document_id, document_ids),
            (Document, Document.workspace_id, spaces),
            (KnowledgeBase, KnowledgeBase.id, bases),
            (Product, Product.id, products),
            (Membership, Membership.workspace_id, spaces),
            (Workspace, Workspace.id, spaces),
            (User, User.id, list(users.values())),
        ):
            check(
                session.scalar(select(func.count()).select_from(model).where(column.in_(ids))) == 0,
                f"{model.__tablename__} 测试记录已回滚",
            )
    check(not root.exists(), "临时文件目录已清理")
    print(f"文档上传业务验证通过：{checked} 项")


if __name__ == "__main__":
    main()
