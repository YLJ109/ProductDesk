from datetime import datetime  # 日期时间
from typing import Literal  # 限制角色取值
from uuid import UUID  # 用户、空间编号类型

from sqlalchemy import select  # 构造查询
from sqlalchemy.orm import Session  # 数据库会话

from app.models.invitation import Invitation  # 邀请表模型

def create_invitation(session: Session, *,workspace_id: UUID, email: str, role: Literal["admin", "member"]
                      , token_digest: str,invited_by: UUID,expires_at: datetime) -> Invitation:
    invitation = Invitation(
        workspace_id=workspace_id,
        email=email,
        role=role,
        token_digest=token_digest,
        invited_by=invited_by,
        expires_at=expires_at
    )

    session.add(invitation)
    session.flush()

    return invitation

def get_invitation_for_update(session: Session, *, token_digest: str) -> Invitation | None:

    statement = select(Invitation).where(Invitation.token_digest == token_digest)
    statement = statement.with_for_update()

    return session.scalar(statement)