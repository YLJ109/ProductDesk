import logging
from typing import BinaryIO  # 可读取、可移动读取位置的二进制文件
from uuid import UUID  # 空间、知识库、用户等编号的类型

from pydantic import ValidationError
from sqlalchemy.orm import Session  # 数据库会话

from app.common.utils import upload_validation
from app.integrations import storage
from app.integrations.exceptions import FileStorageError
from app.modules.knowledge.dispatch import enqueue_parse_job  # 将解析任务发送到队列
from app.modules.knowledge.exceptions import (
    DocumentNotFoundError,
    DocumentPreviewNotReadyError,
    KnowledgeBaseNotFoundError,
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
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.repositories import product as product_repository
from app.modules.rag.schemas import ParsedDocument
from app.modules.workspaces.services.workspace import (
    require_workspace_manager,  # 上传时要求管理员权限
    require_workspace_member,  # 查询时先检查有效成员身份
)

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

    stored: storage.StoredFile | None = None  # 文件保存成功后才有值

    with session.begin():  # 统一管理本次数据库写入
        # 只有空间所有者、管理员可以上传资料。
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)

        knowledge_base = knowledge_base_repository.get_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
        )

        if knowledge_base is None:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

        # 如果关联产品，必须确认产品也属于当前空间。
        if product_id is not None:
            product = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)

            if product is None:
                raise ProductNotFoundError("产品不存在或不可访问")

        safe_name = upload_validation.normalize_upload_filename(filename)
        suffix = upload_validation.validate_upload_extension(safe_name)

        if suffix == ".pdf":
            upload_validation.validate_pdf_upload(source)
        else:
            upload_validation.validate_text_upload(source)

        stored = storage.save_upload(source)  # 保存文件，取得摘要和实际大小

        try:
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

            job = job_repository.create_parse_job(
                session, workspace_id=workspace_id, document_version_id=version.id
            )  # 为本次版本创建解析任务

            result = DocumentUploadResponse(
                document=DocumentRead.model_validate(document),  # 文档信息
                version=DocumentVersionRead.model_validate(version),  # 版本信息
                job=JobRead.model_validate(job),  # 任务编号、状态和进度
            )

        except Exception:
            # 提交前写入或响应数据校验失败，清理本次保存的文件。
            logger.exception("upload transaction failed workspace_id=%s", workspace_id)
            try:
                storage.delete_upload(stored.object_key)
            except Exception:
                logger.exception("upload cleanup failed workspace_id=%s", workspace_id)
                raise
            raise  # 继续抛出异常，让外层事务回滚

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
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, page: int = 1, page_size: int = 10
) -> DocumentListResponse:
    """检查知识库可见范围，返回文档分页列表。"""

    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码至少为 1，每页条数须为 1～100")

    membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)

    knowledge_base = knowledge_base_repository.get_knowledge_base(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
    )

    if knowledge_base is None:
        raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

    is_manager = membership.role in ("owner", "admin")

    if knowledge_base.visibility == "managers" and not is_manager:
        # 隐藏内部知识库是否存在，与查询不到时返回相同提示。
        raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

    documents = document_repository.list_documents(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )

    total = document_repository.count_documents(session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id)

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
        membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        knowledge_base = knowledge_base_repository.get_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
        )

        if knowledge_base is None:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

        is_manager = membership.role in ("owner", "admin")  # 所有者、管理员可以查看内部知识库
        if knowledge_base.visibility == "managers" and not is_manager:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

        document = document_repository.get_document_by_id(session, workspace_id=workspace_id, document_id=document_id)
        if document is None or document.knowledge_base_id != knowledge_base_id:
            raise DocumentNotFoundError("文档不存在或不可访问")

        version = document_repository.get_document_version(session, workspace_id=workspace_id, version_id=version_id)
        if version is None or version.document_id != document_id:
            raise DocumentNotFoundError("文档版本不存在或不可访问")

        if not version.parsed_object_key or version.status in ("uploaded", "failed"):
            raise DocumentPreviewNotReadyError("当前版本尚无可预览的解析结果")

        filename = document.filename  # 拷贝普通数据，避免事务结束后再次读取数据库对象
        object_key = version.parsed_object_key  # 产物位置只能从数据库取得
        parser_version = version.parser_version  # 用于核对文件与数据库记录是否一致

    raw_content = storage.read_parsed_content(object_key)  # 事务结束后读取文件

    try:
        content = ParsedDocument.model_validate_json(raw_content)  # 校验 JSON 和字段结构
    except ValidationError:
        raise FileStorageError("解析结果格式无效") from None

    if content.parser_version != parser_version:
        raise FileStorageError("解析结果与版本记录不一致")

    return DocumentPreviewResponse(document_id=document_id, version_id=version_id, filename=filename, content=content)


def list_document_versions(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, document_id: UUID, user_id: UUID
) -> list[DocumentVersionRead]:
    """检查访问权限，返回指定文档最近 100 个版本。"""
    with session.begin():
        membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        knowledge_base = knowledge_base_repository.get_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
        )

        if knowledge_base is None:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

        is_manager = membership.role in ("owner", "admin")  # 所有者和管理员可访问内部知识库
        if knowledge_base.visibility == "managers" and not is_manager:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

        document = document_repository.get_document_by_id(session, workspace_id=workspace_id, document_id=document_id)
        if document is None or document.knowledge_base_id != knowledge_base_id:
            raise DocumentNotFoundError("文档不存在或不可访问")

        versions = document_repository.list_document_versions(
            session, workspace_id=workspace_id, document_id=document_id
        )
        result = [DocumentVersionRead.model_validate(version) for version in versions]

    return result  # 返回普通响应对象，不暴露原文件和解析产物的存储路径
