import logging
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy import func, select, update  # 数据库时间、查询、更新

from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.document import Document  # 文档表
from app.modules.knowledge.models.document_version import DocumentVersion  # 文档版本表
from app.modules.knowledge.models.knowledge_base import KnowledgeBase  # 知识库表


logger = logging.getLogger(__name__)

def create_parse_job(session: Session,*, workspace_id: UUID,document_version_id: UUID)->Job:
    job = Job(workspace_id=workspace_id,document_version_id=document_version_id,type="parse_document")
    session.add(job)
    session.flush()
    return job

def get_job_by_id(session: Session, *, workspace_id: UUID, job_id: UUID) -> Job | None:
    statement = select(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 分别匹配任务编号和空间编号
    return session.scalar(statement)  # 查不到时返回 None

def get_job_knowledge_base(session: Session, *, workspace_id: UUID, job_id: UUID) -> KnowledgeBase | None:
    """查询任务所属的知识库，排除跨空间记录和已删除文档。"""
    statement = select(KnowledgeBase).select_from(Job)  # 从任务出发，查询所属知识库
    statement = statement.join(DocumentVersion, DocumentVersion.id == Job.document_version_id)  # 任务关联版本
    statement = statement.join(Document, Document.id == DocumentVersion.document_id)  # 版本关联文档
    statement = statement.join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)  # 文档关联知识库
    statement = statement.where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和空间
    statement = statement.where(Document.workspace_id == workspace_id, KnowledgeBase.workspace_id == workspace_id)  # 关联记录也必须属于当前空间
    statement = statement.where(Document.deleted_at.is_(None))  # 已删除文档的任务不再对外展示
    return session.scalar(statement)  # 找不到有效关联时返回 None

def claim_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID) -> Job | None:
    """原子领取排队中的解析任务，事务由调用方提交。"""
    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和所属空间
    statement = statement.where(Job.type == "parse_document", Job.status == "queued")  # 只领取尚未执行的解析任务
    statement = statement.values(status="running", attempt=Job.attempt + 1, progress=0, error_code=None, heartbeat_at=func.now())  # 更新状态、次数和心跳
    statement = statement.returning(Job)  # 返回本次成功更新的任务
    job = session.scalars(statement).one_or_none()
    logger.debug("job claim workspace_id=%s job_id=%s matched=%s transaction=pending", workspace_id, job_id, job is not None)  # 此时事务尚未提交
    return job

def heartbeat_parse_job(session:Session,*,workspace_id:UUID,job_id:UUID,attempt:int,progress:int)->bool:
    if not 0 <= progress <= 99:
        raise ValueError("执行中的进度必须为 0～99")
    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和所属空间
    statement = statement.where(Job.type == "parse_document", Job.status == "running", Job.attempt == attempt)  # 只更新当前尝试的任务
    statement = statement.values(heartbeat_at=func.now(),progress=func.greatest(Job.progress,progress))  # 更新心跳和进度
    statement = statement.returning(Job)  # 返回本次成功更新的任务
    return session.scalar(statement) is not None

def succeed_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """将当前执行轮次标记为成功，事务由业务层提交。"""
    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和空间
    statement = statement.where(Job.type == "parse_document", Job.status == "running", Job.attempt == attempt)  # 只允许当前执行者完成任务
    statement = statement.values(status="succeeded", progress=100, error_code=None, heartbeat_at=func.now())  # 完成后进度为 100
    statement = statement.returning(Job.id)
    return session.scalar(statement) is not None  # 返回是否成功更新


def fail_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, error_code: str) -> bool:
    """将当前执行轮次标记为失败，保留失败前的进度。"""
    if not error_code or len(error_code) > 100:
        raise ValueError("错误标识长度必须为 1～100")

    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和空间
    statement = statement.where(Job.type == "parse_document", Job.status == "running", Job.attempt == attempt)  # 旧执行者不能覆盖新结果
    statement = statement.values(status="failed", error_code=error_code, heartbeat_at=func.now())  # 失败时不把进度改成 100
    statement = statement.returning(Job.id)
    return session.scalar(statement) is not None  # 返回是否成功更新