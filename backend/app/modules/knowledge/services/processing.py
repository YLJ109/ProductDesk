"""文档后台处理：解析主流程、短事务步骤和索引步骤。"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime  # 带时区的超时截止时间
from typing import Literal
from uuid import UUID

from langchain_core.documents import Document as TextDocument
from langchain_milvus import Milvus
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations import storage  # 文件读取、保存和清理
from app.integrations.exceptions import FileStorageError  # 文件存储异常
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.repositories import job as job_repository
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.exceptions import DocumentParseError  # 文档解析异常
from app.modules.rag.parser import parse_document, read_parsed_document
from app.modules.rag.schemas import ParsedDocument
from app.modules.rag.vector_store import add_document_chunks
from app.modules.workspaces.repositories.workspace import append_workspace_audit

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ParseJobInput:
    """解析任务的只读输入，不携带数据库会话。"""

    document_version_id: UUID  # 文档版本编号，用于保存解析产物
    filename: str  # 原文件名，用于选择解析器
    object_key: str  # 原文件的相对存储标识


@dataclass(frozen=True)
class IndexJobInput:
    """索引需要的数据，不携带数据库会话。"""

    version_id: UUID
    document_id: UUID
    knowledge_base_id: UUID
    content_format: Literal["text", "markdown"]
    content: ParsedDocument


def run_parse_job(
    session: Session, *, workspace_id: UUID, job_id: UUID, heartbeat: Callable[[int], bool] | None = None
) -> bool:
    """执行一次解析流程，调用时会话不能已有事务。"""
    attempt = start_parse_job(session, workspace_id=workspace_id, job_id=job_id)

    if attempt is None:
        return False  # 未领取到任务，不重复执行

    pulse = (lambda: heartbeat(attempt)) if heartbeat is not None else None  # 固定本次领取的执行轮次

    try:
        source = get_parse_job_input(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if source is None:
            return False  # 执行权已失效
        if pulse is not None and not pulse():
            return False  # 执行权失效，不再读取和解析文件

        content = storage.read_upload(source.object_key)
        parsed = parse_document(source.filename, content, heartbeat=pulse)

        if pulse is not None and not pulse():
            return False  # 保存产物前再次检查，避免旧轮次继续写文件

        result_bytes = parsed.model_dump_json().encode("utf-8")
        object_key = storage.save_parsed_content(source.document_version_id, result_bytes)  # 每次执行保存为独立文件

    except Exception as exc:
        error_code = "document_parse_failed"
        if isinstance(exc, FileStorageError):
            error_code = "file_storage_failed"
        elif not isinstance(exc, DocumentParseError):
            error_code = "parse_execution_failed"
        try:
            fail_parse_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt, error_code=error_code)
        except Exception:
            logger.exception("parse failure cleanup deferred workspace_id=%s job_id=%s", workspace_id, job_id)
        raise  # 保留原始失败；收尾不可用时由超时扫描兜底

    completed = complete_parse_job(
        session,
        workspace_id=workspace_id,
        job_id=job_id,
        attempt=attempt,
        object_key=object_key,
        parser_version=parsed.parser_version,
    )  # 提交异常向外传播，保留产物以便核对实际提交结果

    if not completed:
        storage.delete_parsed_content(object_key)  # 明确未关联成功，只清理本次产物
        return False

    return True  # 任务完成，解析结果已关联到版本


def start_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID) -> int | None:
    """领取任务并启动版本解析，调用时会话不能已有事务。"""
    with session.begin():  # 任务领取和版本状态一起提交或回滚
        job = job_repository.claim_parse_job(session, workspace_id=workspace_id, job_id=job_id)

        if job is None:
            return None  # 任务不存在、空间不匹配或已被领取

        started = document_repository.mark_document_parsing(
            session,
            workspace_id=workspace_id,
            version_id=job.document_version_id,  # 使用任务关联的版本
        )

        if not started:
            raise RuntimeError("文档版本无法开始解析")  # 同时撤销任务领取和轮次递增

        attempt = job.attempt  # 提交前取出本次执行轮次

    return attempt


def get_parse_job_input(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> ParseJobInput | None:
    """读取当前轮次的解析输入，调用时会话不能已有事务。"""
    with session.begin():  # 只在查询期间保持事务
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)

        if job is None:
            return None  # 任务不存在或空间不匹配

        if job.type != "parse_document" or job.status != "running" or job.attempt != attempt:
            return None  # 当前执行者已无权继续处理

        version = document_repository.get_document_version(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )

        if version is None:
            raise RuntimeError("解析任务关联的文档版本不可访问")

        if version.status != "parsing" or version.parsed_object_key is not None:
            raise RuntimeError("文档版本不满足解析条件")

        document = document_repository.get_document_by_id(
            session, workspace_id=workspace_id, document_id=version.document_id
        )

        if document is None:
            raise RuntimeError("解析任务关联的文档不可访问")

        result = ParseJobInput(
            document_version_id=version.id, filename=document.filename, object_key=version.object_key
        )  # 在事务内取出普通字段，不把数据库对象带出去

    return result  # 事务结束后，再读取文件和调用解析器


def complete_parse_job(
    session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, object_key: str, parser_version: str
) -> bool:
    """完成解析、关联正文并创建索引任务，三步一起提交。"""
    with session.begin():
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)
        if job is None:
            return False

        completed = job_repository.succeed_parse_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if not completed:
            return False

        attached = document_repository.attach_parsed_content(
            session,
            workspace_id=workspace_id,
            version_id=job.document_version_id,
            object_key=object_key,
            parser_version=parser_version,
        )
        if not attached:
            raise RuntimeError("文档版本无法关联解析结果")

        job_repository.create_index_job(session, workspace_id=workspace_id, document_version_id=job.document_version_id)

    return True


def fail_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, error_code: str) -> bool:
    """将当前轮次和文档版本一起标记失败，调用时会话不能已有事务。"""
    with session.begin():
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)

        if job is None:
            return False  # 任务不存在或不属于当前空间

        failed = job_repository.fail_parse_job(
            session, workspace_id=workspace_id, job_id=job_id, attempt=attempt, error_code=error_code
        )  # 只允许当前执行轮次报告失败

        if not failed:
            return False  # 旧轮次或已结束的任务不再更新

        marked = document_repository.mark_document_parse_failed(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )  # 同步任务关联版本的状态

        if not marked:
            raise RuntimeError("文档版本无法标记解析失败")  # 同时回滚任务失败状态

    return True


def refresh_parse_job_heartbeat(
    session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, progress: int = 0
) -> bool:
    """更新当前执行轮次的心跳，调用时会话不能已有事务。"""
    with session.begin():
        updated = job_repository.heartbeat_parse_job(
            session,
            workspace_id=workspace_id,
            job_id=job_id,
            attempt=attempt,  # 执行轮次，旧轮次不能更新新任务
            progress=progress,  # 默认 0，仅更新心跳，不虚构解析进度
        )

    return updated  # 事务提交成功后才返回更新结果


def expire_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, cutoff: datetime) -> bool:
    """将仍然超时的任务及其文档版本一起标记失败。"""
    with session.begin():
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)

        if job is None:
            return False  # 任务不存在或空间不匹配

        expired = job_repository.fail_stale_parse_job(
            session,
            workspace_id=workspace_id,
            job_id=job_id,
            attempt=attempt,  # 扫描时取得的执行轮次
            cutoff=cutoff,  # 更新时重新检查心跳时间
        )

        if not expired:
            return False  # 心跳已恢复、任务已结束或轮次变化，不修改版本

        marked = document_repository.mark_document_parse_failed(
            session,
            workspace_id=workspace_id,
            version_id=job.document_version_id,  # 使用任务实际关联的版本
        )

        if not marked:
            raise RuntimeError("超时任务关联的文档版本无法标记失败")

    return True


def start_index_job(session: Session, *, workspace_id: UUID, job_id: UUID) -> int | None:
    """同时领取索引任务并切换版本状态，返回执行轮次。"""
    with session.begin():
        job = job_repository.claim_index_job(session, workspace_id=workspace_id, job_id=job_id)
        if job is None:
            return None

        changed = document_repository.mark_document_chunking(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if not changed:
            raise RuntimeError("文档版本不满足索引条件")

        attempt = job.attempt

    return attempt


def load_index_job_input(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> IndexJobInput | None:
    """读取当前索引轮次对应的解析正文。"""
    with session.begin():
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)
        if job is None:
            return None
        if job.type != "index_document" or job.status != "running" or job.attempt != attempt:
            return None

        version = document_repository.get_document_version(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if version is None or version.status != "chunking" or not version.parsed_object_key:
            raise RuntimeError("文档版本不满足切分条件")

        document = document_repository.get_document_by_id(
            session, workspace_id=workspace_id, document_id=version.document_id
        )
        if document is None:
            raise RuntimeError("索引任务关联的文档不可访问")

        version_id = version.id
        document_id = document.id
        knowledge_base_id = document.knowledge_base_id
        object_key = version.parsed_object_key
        parser_version = version.parser_version
        content_format: Literal["text", "markdown"] = (
            "text" if document.filename.lower().endswith(".txt") else "markdown"
        )

    raw_content = storage.read_parsed_content(object_key)  # 事务结束后读取文件
    content = read_parsed_document(raw_content, parser_version=parser_version)

    return IndexJobInput(
        version_id=version_id,
        document_id=document_id,
        knowledge_base_id=knowledge_base_id,
        content_format=content_format,
        content=content,
    )


def save_index_parents(
    session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, parents: list[TextDocument]
) -> bool:
    """保存父片段并进入向量化阶段。"""
    if not parents:
        raise ValueError("父片段不能为空")

    with session.begin():
        job = job_repository.lock_running_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if job is None:
            return False

        version = document_repository.get_document_version(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if version is None or version.status != "chunking":
            return False

        document_repository.save_parent_chunks(session, version_id=version.id, parents=parents)
        version.status = "embedding"

    return True


def fail_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """将当前索引任务和文档版本一起标记失败。"""
    with session.begin():
        job = job_repository.lock_running_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if job is None:
            return False

        version = document_repository.get_document_version(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if version is None or version.status not in ("chunking", "embedding"):
            raise RuntimeError("文档版本不满足索引失败条件")

        job.status = "failed"
        job.error_code = "index_failed"
        version.status = "failed"

    return True


def expire_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, cutoff: datetime) -> bool:
    """锁定并收尾超时索引；旧轮次或已完成的任务不能被覆盖。"""
    with session.begin():
        job = job_repository.lock_running_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if job is None or (job.heartbeat_at or job.updated_at) > cutoff:
            return False
        version = document_repository.get_document_version(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if version is None or version.status not in ("chunking", "embedding"):
            return False
        job.status, job.error_code, version.status = "failed", "index_timeout", "failed"
    return True


def requeue_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """同时重排索引任务和重置版本，供内部流程调用。"""
    with session.begin():
        job = job_repository.requeue_failed_index_job(
            session, workspace_id=workspace_id, job_id=job_id, attempt=attempt
        )
        if job is None:
            return False

        reset = document_repository.reset_failed_document_index(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if not reset:
            raise RuntimeError("文档版本当前不能重新索引")

    return True


def run_index_job(session: Session, store: Milvus, *, workspace_id: UUID, job_id: UUID) -> bool:
    """读取正文、切分、入库，完成后将版本标记为就绪。"""
    attempt = start_index_job(session, workspace_id=workspace_id, job_id=job_id)
    if attempt is None:
        return False

    try:
        source = load_index_job_input(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if source is None:
            return False

        settings = get_settings()
        parents, children = split_parent_child_document(
            source.content,
            content_format=source.content_format,
            parent_chunk_size=settings.parent_chunk_size,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            version_id=source.version_id,
        )
        saved = save_index_parents(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt, parents=parents)
        if not saved:
            return False

        add_document_chunks(
            store,
            children,
            workspace_id=workspace_id,
            knowledge_base_id=source.knowledge_base_id,
            document_id=source.document_id,
            version_id=source.version_id,
        )
    except Exception:
        try:
            fail_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        except Exception:
            logger.exception("index failure cleanup deferred workspace_id=%s job_id=%s", workspace_id, job_id)
        raise

    return complete_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)


def complete_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """完成索引并发布版本，任务与生效指针一起提交。"""
    session.expire_all()
    with session.begin():
        job = job_repository.lock_running_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)
        if job is None:
            return False

        version = document_repository.get_document_version(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if version is None or version.status != "embedding":
            raise RuntimeError("文档版本不满足索引完成条件")

        document = document_repository.get_document_by_id(
            session, workspace_id=workspace_id, document_id=version.document_id
        )
        if document is None:
            raise RuntimeError("索引任务关联的文档不可访问")

        published = document_repository.publish_document_version(
            session,
            workspace_id=workspace_id,
            knowledge_base_id=document.knowledge_base_id,
            document_id=document.id,
            version_id=version.id,
            expected_status="embedding",
        )
        if not published:
            raise RuntimeError("文档版本无法发布")
        # 零 UUID 明确表示系统 Worker，不冒充上传人或空间所有者。
        append_workspace_audit(
            session,
            workspace_id=workspace_id,
            actor_id=UUID(int=0),
            target_id=document.id,
            action="document.published",
            changes={"actor_type": "system", "job_id": str(job.id), "version_id": str(version.id)},
        )

        job.status = "succeeded"
        job.progress = 100
        job.error_code = None

    return True
