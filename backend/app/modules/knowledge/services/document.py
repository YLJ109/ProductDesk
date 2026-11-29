import logging
from typing import BinaryIO  # 可读取、可移动读取位置的二进制文件
from uuid import UUID  # 空间、知识库、用户等编号的类型

from langchain_milvus import Milvus
from sqlalchemy.orm import Session  # 数据库会话

from app.common.utils import upload_validation
from app.integrations import storage
from app.modules.knowledge.dispatch import enqueue_parse_job  # 将解析任务发送到队列
from app.modules.knowledge.exceptions import (
    DocumentNotFoundError,
    DocumentPreviewNotReadyError,
    KnowledgeBaseNotFoundError,
)
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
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
from app.modules.rag.vector_store import create_index_store, search_document_chunks
from app.modules.workspaces.exceptions import WorkspaceNotFoundError
from app.modules.workspaces.repositories import workspace as workspace_repository
from app.modules.workspaces.services.workspace import require_workspace_manager  # 上传时要求管理员权限
from app.core.config import get_settings
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseAnswerResponse, KnowledgeBaseAnswerSource
from app.modules.rag.answer import generate_answer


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
    stored = storage.save_upload(source)  # 文件校验和写入期间不持有数据库事务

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
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, page: int = 1, page_size: int = 10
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


def search_parent_chunks(
    session: Session, store: Milvus | None = None, *, workspace_id: UUID,
    knowledge_base_id: UUID, user_id: UUID, query: str, top_k: int,
) -> list[DocumentParentChunk]:
    """检索子片段，返回当前有权读取的父正文。"""
    query = query.strip()
    if not query:
        raise ValueError("问题不能为空")
    if not 1 <= top_k <= 100:
        raise ValueError("检索数量须为 1～100")

    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id,
        )
        version_ids = document_repository.list_active_version_ids(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
        )

    if not version_ids:
        return []

    owns_store = store is None  # 只关闭本函数创建的客户端
    if owns_store:
        store = create_index_store()

    try:
        children = search_document_chunks(
            store, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
            version_ids=version_ids, query=query, top_k=top_k,
        )
    finally:
        if owns_store:
            store.client.close()

    parent_ids = [UUID(child.metadata["parent_id"]) for child in children]

    session.expire_all()  # 检索期间可能发生撤权或版本切换
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id,
        )
        parents = document_repository.get_parent_chunks(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, parent_ids=parent_ids,
        )

    return parents

def prepare_answer_sources(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID,
    user_id: UUID, query: str, top_k: int,
) -> list[KnowledgeBaseAnswerSource]:
    """检索并限制参考正文长度。"""
    parents = search_parent_chunks(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
        user_id=user_id, query=query, top_k=top_k,
    )

    sources = []
    remaining = get_settings().rag_context_max_chars

    for parent in parents:
        if remaining <= 0:
            break
        content = parent.content[:remaining]
        sources.append(KnowledgeBaseAnswerSource(
            number=len(sources) + 1, id=parent.id, version_id=parent.version_id,
            title=parent.title[:200], content=content,
        ))
        remaining -= len(content)

    return sources


def check_answer_sources(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID,
    user_id: UUID, sources: list[KnowledgeBaseAnswerSource],
) -> None:
    """重新检查访问权限和参考版本。"""
    session.expire_all()
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id,
        )
        current = document_repository.get_parent_chunks(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
            parent_ids=[source.id for source in sources],
        )
        if {parent.id for parent in current} != {source.id for source in sources}:
            raise DocumentNotFoundError("参考文档已变化，请重新提问")


def answer_knowledge_base(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID,
    user_id: UUID, query: str, top_k: int,
) -> KnowledgeBaseAnswerResponse:
    """普通问答接口，复用来源处理。"""
    sources = prepare_answer_sources(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
        user_id=user_id, query=query, top_k=top_k,
    )
    if not sources:
        return KnowledgeBaseAnswerResponse(answer="知识库中没有找到相关资料，暂时无法回答。", sources=[])

    context = "\n\n".join(f"[{source.number}] {source.title}\n{source.content}" for source in sources)
    answer = generate_answer(query, context)
    check_answer_sources(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
        user_id=user_id, sources=sources,
    )
    return KnowledgeBaseAnswerResponse(answer=answer, sources=sources)
