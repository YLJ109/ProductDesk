import logging
from typing import BinaryIO  # 可读取、可移动读取位置的二进制文件
from uuid import UUID  # 空间、知识库、用户等编号的类型

from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.repositories import knowledge_base as knowledge_base_repository
from app.modules.products.repositories import product as product_repository
from app.modules.knowledge.schemas.document import (
    DocumentListResponse,
    DocumentRead,
    DocumentUploadResponse,
    DocumentVersionRead,
)
from app.modules.workspaces.services.workspace import (
    require_workspace_manager,  # 上传时要求管理员权限
    require_workspace_member,  # 查询时先检查有效成员身份
)
from app.integrations import storage
from app.common.utils import upload_validation
from app.modules.knowledge.repositories import job as job_repository  # 任务数据库操作
from app.modules.knowledge.schemas.job import JobRead  # 任务响应结构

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
        require_workspace_manager(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
        )

        knowledge_base = knowledge_base_repository.get_knowledge_base(
            session,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
        )

        if knowledge_base is None:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")

        # 如果关联产品，必须确认产品也属于当前空间。
        if product_id is not None:
            product = product_repository.get_product_by_id(
                session,
                product_id,
                workspace_id=workspace_id,
            )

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
                session,
                document_id=document.id,
                object_key=stored.object_key,
            )

            job = job_repository.create_parse_job(session, workspace_id=workspace_id,
                                                  document_version_id=version.id)  # 为本次版本创建解析任务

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

    logger.info("upload committed workspace_id=%s document_id=%s job_id=%s", workspace_id, result.document.id, result.job.id)
    return result  # 离开事务块后，才返回成功结果

def list_documents(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    page: int = 1,
    page_size: int = 10,
) -> DocumentListResponse:
    """检查知识库可见范围，返回文档分页列表。"""

    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码至少为 1，每页条数须为 1～100")

    membership = require_workspace_member(
        session,
        workspace_id=workspace_id,
        user_id=user_id,
    )

    knowledge_base = knowledge_base_repository.get_knowledge_base(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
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

    total = document_repository.count_documents(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
    )

    return DocumentListResponse(
        items=[DocumentRead.model_validate(document) for document in documents],
        total=total,
        page=page,
        page_size=page_size,
    )