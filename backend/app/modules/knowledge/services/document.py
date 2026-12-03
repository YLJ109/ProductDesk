import logging
from typing import BinaryIO  # 可读取、可移动读取位置的二进制文件
from uuid import UUID  # 空间、知识库、用户等编号的类型

from sqlalchemy.orm import Session  # 数据库会话

from app.common.utils import upload_validation
from app.integrations import storage
from app.integrations.exceptions import EmptyStoredFileError, StoredFileTooLargeError
from app.modules.knowledge.dispatch import enqueue_parse_job  # 将解析任务发送到队列
from app.modules.knowledge.exceptions import (
    DocumentNotFoundError,
    DocumentPreviewNotReadyError,
    KnowledgeBaseNotFoundError,
    UploadTooLargeError,
    UploadValidationError,
)
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.repositories import job as job_repository  # 任务数据库操作
from app.modules.knowledge.repositories import knowledge_base as knowledge_base_repository
from app.modules.knowledge.schemas.document import (
    DocumentListResponse,
    DocumentPreviewResponse,
    DocumentRead,
    DocumentUploadResponse,
    DocumentVersionRead,
)
from app.modules.knowledge.schemas.job import JobRead  # 任务响应结构
from app.modules.knowledge.services.knowledge_base import require_readable_knowledge_base
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.repositories import product as product_repository
from app.modules.rag.parser import read_parsed_document
from app.modules.workspaces.exceptions import WorkspaceNotFoundError
from app.modules.workspaces.repositories import workspace as workspace_repository
from app.modules.workspaces.services.workspace import require_workspace_manager  # 上传时要求管理员权限

logger = logging.getLogger(__name__)


def upload_document(
    session: Session,
    source: BinaryIO,
    *,
    filename: str | None,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    product_id: UUID | None = None,
) -> DocumentUploadResponse:
    """检查上传权限，保存原文件，创建文档和初始版本。"""

    def require_upload_target() -> None:
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
        knowledge_base = knowledge_base_repository.get_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
        )
        if knowledge_base is None:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")
        if product_id is not None:
            product = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
            if product is None:
                raise ProductNotFoundError("产品不存在或不可访问")

    with session.begin():
        require_upload_target()  # 先鉴权，避免未授权用户消耗文件处理资源

    safe_name = upload_validation.normalize_upload_filename(filename)
    suffix = upload_validation.validate_upload_extension(safe_name)
    if suffix == ".pdf":
        upload_validation.validate_pdf_upload(source)
    else:
        upload_validation.validate_text_upload(source)
    try:
        stored = storage.save_upload(source)  # 文件校验和写入期间不持有数据库事务
    except StoredFileTooLargeError as error:
        raise UploadTooLargeError(str(error)) from error
    except EmptyStoredFileError as error:
        raise UploadValidationError(str(error)) from error

    committing = False
    try:
        session.expire_all()  # 第二次检查必须读取当前成员权限
        with session.begin():
            workspace = workspace_repository.get_workspace_for_update(session, workspace_id=workspace_id)
            if workspace is None or workspace.status != "active":
                raise WorkspaceNotFoundError("工作空间不存在或不可访问")
            require_upload_target()  # 与成员变更共用空间锁，关闭文件处理期间的撤权窗口
            document = document_repository.create_document(
                session,
                workspace_id=workspace_id,
                knowledge_base_id=knowledge_base_id,
                product_id=product_id,
                filename=safe_name,
                content_hash=stored.content_hash,
                size_bytes=stored.size_bytes,
            )
            version = document_repository.create_document_version(
                session, document_id=document.id, object_key=stored.object_key
            )
            job = job_repository.create_parse_job(session, workspace_id=workspace_id, document_version_id=version.id)
            result = DocumentUploadResponse(
                document=DocumentRead.model_validate(document),
                version=DocumentVersionRead.model_validate(version),
                job=JobRead.model_validate(job),
            )
            workspace_repository.append_workspace_audit(
                session,
                workspace_id=workspace_id,
                actor_id=user_id,
                target_id=document.id,
                action="document.uploaded",
                changes={"version_id": str(version.id), "job_id": str(job.id)},
            )
            committing = True  # 从这里开始，异常可能表示提交结果未知，不能直接删文件
    except Exception:
        logger.exception("upload transaction failed workspace_id=%s commit_started=%s", workspace_id, committing)
        if not committing:
            try:
                storage.delete_upload(stored.object_key)
            except Exception:
                logger.exception("upload cleanup deferred workspace_id=%s", workspace_id)
        raise

    logger.info(
        "upload committed workspace_id=%s document_id=%s job_id=%s", workspace_id, result.document.id, result.job.id
    )

    try:
        enqueue_parse_job(workspace_id=workspace_id, job_id=result.job.id)  # 数据库提交后再发送任务
    except Exception:
        logger.exception(
            "parse dispatch failed workspace_id=%s job_id=%s", workspace_id, result.job.id
        )  # 上传已经成功，保留文件和排队任务供后续补投

    return result  # 返回上传成功，不代表解析已经完成


def list_documents(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    page: int = 1,
    page_size: int = 10,
    q: str = "",
) -> DocumentListResponse:
    """检查知识库可见范围，返回文档分页列表。"""

    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码至少为 1，每页条数须为 1～100")

    require_readable_knowledge_base(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
    )

    documents = document_repository.list_documents(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        offset=(page - 1) * page_size,
        limit=page_size,
        **({"q": q} if q else {}),
    )

    total = document_repository.count_documents(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, **({"q": q} if q else {})
    )

    return DocumentListResponse(
        items=[DocumentRead.model_validate(document) for document in documents],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_document_preview(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, document_id: UUID, version_id: UUID, user_id: UUID
) -> DocumentPreviewResponse:
    """检查访问权限并读取指定版本的正文；调用时会话不能已有事务。"""
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )

        document = document_repository.get_document_by_id(session, workspace_id=workspace_id, document_id=document_id)
        if document is None or document.knowledge_base_id != knowledge_base_id:
            raise DocumentNotFoundError("文档不存在或不可访问")

        version = document_repository.get_document_version(session, workspace_id=workspace_id, version_id=version_id)
        if version is None or version.document_id != document_id:
            raise DocumentNotFoundError("文档版本不存在或不可访问")

        # 索引失败不影响已有正文预览，正文内容仍由后续读取逻辑校验。
        if not version.parsed_object_key or version.status == "uploaded":
            raise DocumentPreviewNotReadyError("当前版本尚无可预览的解析结果")

        filename = document.filename  # 拷贝普通数据，避免事务结束后再次读取数据库对象
        object_key = version.parsed_object_key  # 产物位置只能从数据库取得
        parser_version = version.parser_version  # 用于核对文件与数据库记录是否一致

    raw_content = storage.read_parsed_content(object_key)  # 事务结束后读取文件

    content = read_parsed_document(raw_content, parser_version=parser_version)

    return DocumentPreviewResponse(document_id=document_id, version_id=version_id, filename=filename, content=content)


def list_document_versions(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, document_id: UUID, user_id: UUID
) -> list[DocumentVersionRead]:
    """检查访问权限，返回指定文档最近 100 个版本。"""
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )

        document = document_repository.get_document_by_id(session, workspace_id=workspace_id, document_id=document_id)
        if document is None or document.knowledge_base_id != knowledge_base_id:
            raise DocumentNotFoundError("文档不存在或不可访问")

        versions = document_repository.list_document_versions(
            session, workspace_id=workspace_id, document_id=document_id
        )
        result = [DocumentVersionRead.model_validate(version) for version in versions]

    return result  # 返回普通响应对象，不暴露原文件和解析产物的存储路径
