from uuid import UUID
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from app.models.user import User
from sqlalchemy import select, update

# 通过用户 ID 查询账号。
def get_user_by_id(session: Session, user_id: UUID) -> User | None:
    # get：按主键查询；找不到返回 None。
    return session.get(User, user_id)


# 通过规范化邮箱查询账号。
def get_user_by_email(session: Session, email_normalized: str) -> User | None:
    statement = select(User).where(User.email == email_normalized)

    # scalar：取得查询结果中的 User 对象；找不到返回 None。
    return session.scalar(statement)


# 取得已有账号，或者为已验证的邮箱创建账号。
def get_or_create_email_user(session: Session, email_normalized: str) -> User:
    # 只能在邮箱验证码验证成功后调用。
    # 新账号不填写 password_hash，表示等待首次设置密码。
    statement = (
        insert(User)
        .values(email=email_normalized)
        .on_conflict_do_nothing(constraint="uq_users_email")
        .returning(User)
    )

    # 插入成功时返回新用户；邮箱已经存在时不插入，返回 None。
    created = session.scalar(statement)

    if created is not None:
        return created

    # 邮箱已经存在，查询并返回原来的账号。
    existing = get_user_by_email(session, email_normalized)

    if existing is None:
        # 不把异常状态伪装成注册成功。
        raise RuntimeError("邮箱冲突后未能读取用户账号")

    return existing

# 只给正常且尚未设置密码的账号写入首次密码
def set_initial_password(session:Session,user_id:UUID,password_hash:str) -> UUID | None:
    statement = (update(User)
                 .where(User.id == user_id,User.status=="active",User.password_hash.is_(None))
                 .values(password_hash=password_hash)
                 .returning(User.id)
                 .execution_options(synchronize_session=False)
                 )

    return session.scalar(statement)

# 为已经验证邮箱的正常账号重置密码。
# 本函数不验证验证码、不计算哈希、不提交事务。
def reset_password_by_email(session: Session, email_normalized: str, password_hash: str) -> UUID | None:
    # email_normalized：已规范化且经过验证码验证的邮箱。
    # password_hash：业务层计算好的 Argon2id 哈希，不能传入密码原文。
    statement = (
        update(User)
        .where(
            User.email == email_normalized,
            User.status == "active",
        )
        .values(
            password_hash=password_hash,
            # 在数据库中原子加一，使该账号之前签发的会话失效。
            session_version=User.session_version + 1,
        )
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )

    # 更新成功返回 UUID；账号不存在或已禁用时返回 None。
    # 事务提交或回滚仍由 Service 管理。
    return session.scalar(statement)