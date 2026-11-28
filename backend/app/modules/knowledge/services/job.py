from uuid import UUID  # 编号类型

from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.exceptions import JobNotFoundError
from app.modules.knowledge.repositories import job as job_repository  # 任务数据库操作
from app.modules.knowledge.schemas.job import JobRead  # 任务响应结构
from app.modules.workspaces.services.workspace import require_workspace_member  # 检查有效成员身份


def get_job(session: Session, *, workspace_id: UUID, job_id: UUID, user_id: UUID) -> JobRead:
    """检查空间和知识库权限，返回任务信息。"""
    membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)  # 已移除成员、外部用户不能访问
    job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)

    if job is None:
        raise JobNotFoundError("任务不存在或不可访问")

    knowledge_base = job_repository.get_job_knowledge_base(session, workspace_id=workspace_id, job_id=job_id)

    if knowledge_base is None:
        raise JobNotFoundError("任务不存在或不可访问")

    is_manager = membership.role in ("owner", "admin")  # 所有者和管理员可以查看内部知识库

    if knowledge_base.visibility == "managers" and not is_manager:
        raise JobNotFoundError("任务不存在或不可访问")  # 不向普通成员透露内部任务信息

    return JobRead.model_validate(job)  # 将数据库对象转换为接口响应结构