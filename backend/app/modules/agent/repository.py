from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.agent.models import AgentRun

ACTIVE_STATUSES = ("pending", "running", "waiting")


def _query(*, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, conversation_id: UUID):
    return select(AgentRun).where(
        AgentRun.workspace_id == workspace_id,
        AgentRun.knowledge_base_id == knowledge_base_id,
        AgentRun.created_by == user_id,
        AgentRun.conversation_id == conversation_id,
    )


def get_request_run(session: Session, *, request_id: UUID, **scope) -> AgentRun | None:
    return session.scalar(_query(**scope).where(AgentRun.request_id == request_id))


def get_active_run(session: Session, **scope) -> AgentRun | None:
    return session.scalar(_query(**scope).where(AgentRun.status.in_(ACTIVE_STATUSES)))


def get_run(session: Session, *, run_id: UUID, for_update: bool = False, **scope) -> AgentRun | None:
    statement = _query(**scope).where(AgentRun.id == run_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return session.scalar(statement)
