from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.auth.models.user import User


def get_user_by_id(session: Session, user_id: UUID) -> User | None:
    return session.get(User, user_id)


def get_user_by_email(session: Session, email_normalized: str) -> User | None:
    statement = select(User).where(User.email == email_normalized)

    return session.scalar(statement)


def get_or_create_email_user(session: Session, email_normalized: str) -> User:
    statement = (
        insert(User).values(email=email_normalized).on_conflict_do_nothing(constraint="uq_users_email").returning(User)
    )

    created = session.scalar(statement)

    if created is not None:
        return created

    existing = get_user_by_email(session, email_normalized)

    if existing is None:
        raise RuntimeError("邮箱冲突后未能读取用户账号")

    return existing


def set_initial_password(session: Session, user_id: UUID, password_hash: str) -> UUID | None:
    statement = (
        update(User)
        .where(User.id == user_id, User.status == "active", User.password_hash.is_(None))
        .values(password_hash=password_hash)
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )

    return session.scalar(statement)


def reset_password_by_email(session: Session, email_normalized: str, password_hash: str) -> UUID | None:
    statement = (
        update(User)
        .where(
            User.email == email_normalized,
            User.status == "active",
        )
        .values(
            password_hash=password_hash,
            session_version=User.session_version + 1,
        )
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )

    return session.scalar(statement)
