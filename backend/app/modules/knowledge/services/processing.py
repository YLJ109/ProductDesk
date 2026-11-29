from collections.abc import Callable
from dataclasses import dataclass  # 定义仅保存数据的对象
from datetime import datetime  # 带时区的超时截止时间
from uuid import UUID

from sqlalchemy.orm import Session

from app.integrations import storage  # 文件读取、保存和清理
from app.integrations.exceptions import FileStorageError  # 文件存储异常
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.repositories import job as job_repository
from app.modules.rag.exceptions import DocumentParseError  # 文档解析异常
from app.modules.rag.parser import parse_document  # 统一解析入口


def complete_parse_job(
    session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, object_key: str, parser_version: str
) -> bool:
    """完成当前轮次并关联解析产物，调用时会话不能已有事务。"""
    with session.begin():  # 正常结束时提交，抛出异常时回滚
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)

        if job is None:
            return False  # 任务不存在或不属于当前空间

        completed = job_repository.succeed_parse_job(
            session, workspace_id=workspace_id, job_id=job_id, attempt=attempt
        )  # 只允许仍在运行的当前轮次完成任务

        if not completed:
            return False  # 旧轮次或已结束任务不能继续保存结果

        attached = document_repository.attach_parsed_content(
            session,
            workspace_id=workspace_id,
            version_id=job.document_version_id,  # 从任务取得版本，避免关联错文档
            object_key=object_key,  # 本次解析产物的相对存储标识
            parser_version=parser_version,  # 解析器名称及版本
        )

        if not attached:
            raise RuntimeError("文档版本无法关联解析结果")  # 同时回滚任务完成状态

    return True  # 事务提交成功后才返回成功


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

    return attempt  # 提交成功后，将轮次交给 Worker


def fail_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, error_code: str) -> bool:
    """将当前轮次和文档版本一起标记失败，调用时会话不能已有事务。"""
    with session.begin():  # 两项状态更新一起提交或回滚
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

    return True  # 两项状态均提交成功


@dataclass(frozen=True)
class ParseJobInput:
    """解析任务的只读输入，不携带数据库会话。"""

    document_version_id: UUID  # 文档版本编号，用于保存解析产物
    filename: str  # 原文件名，用于选择解析器
    object_key: str  # 原文件的相对存储标识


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


def run_parse_job(
    session: Session, *, workspace_id: UUID, job_id: UUID, heartbeat: Callable[[int], bool] | None = None
) -> bool:
    """执行一次解析流程，调用时会话不能已有事务。"""
    attempt = start_parse_job(session, workspace_id=workspace_id, job_id=job_id)

    if attempt is None:
        return False  # 未领取到任务，不重复执行

    source = get_parse_job_input(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt)

    if source is None:
        return False  # 执行权已失效，停止处理

    pulse = (lambda: heartbeat(attempt)) if heartbeat is not None else None  # 固定本次领取的执行轮次

    try:
        if pulse is not None and not pulse():
            return False  # 执行权失效，不再读取和解析文件

        content = storage.read_upload(source.object_key)
        parsed = parse_document(source.filename, content, heartbeat=pulse)

        if pulse is not None and not pulse():
            return False  # 保存产物前再次检查，避免旧轮次继续写文件

        result_bytes = parsed.model_dump_json().encode("utf-8")
        object_key = storage.save_parsed_content(source.document_version_id, result_bytes)  # 每次执行保存为独立文件

    except (DocumentParseError, FileStorageError) as exc:
        error_code = "document_parse_failed" if isinstance(exc, DocumentParseError) else "file_storage_failed"
        fail_parse_job(
            session,
            workspace_id=workspace_id,
            job_id=job_id,
            attempt=attempt,
            error_code=error_code,  # 数据库只保存简短错误标识
        )
        raise  # 继续交给 Worker 记录异常，不能伪装成执行成功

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

    return True  # 任务和版本均提交成功
