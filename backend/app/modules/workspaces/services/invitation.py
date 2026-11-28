from datetime import UTC, datetime, timedelta  # UTC 时间、当前时间、时间间隔
from uuid import UUID  # 空间和用户编号

from sqlalchemy.orm import Session  # 数据库会话

from app.core.config import get_settings  # 读取邀请有效期
from app.common.utils.security import generate_invitation_token, invitation_token_digest
from app.modules.workspaces.exceptions import WorkspacePermissionError
from app.modules.workspaces.repositories import invitation as invitation_repository  # 邀请数据库操作
from app.modules.workspaces.schemas.invitation import InvitationCreate, InvitationRead
from app.modules.workspaces.services.workspace import require_workspace_manager  # 检查空间管理权限
from app.modules.workspaces.exceptions import WorkspaceMemberAlreadyExistsError
from app.modules.auth.repositories import user as user_repository  # 根据邮箱查询账号
from app.modules.workspaces.repositories import workspace as workspace_repository  # 查询有效成员关系
from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.workspaces.exceptions import InvitationInvalidError
from app.modules.workspaces.exceptions import InvitationEmailMismatchError
from app.integrations import email as mailer
from app.modules.workspaces.exceptions import WorkspaceNotFoundError


def create_invitation(session: Session, data: InvitationCreate,*,workspace_id: UUID,
                      user_id: UUID) -> tuple[InvitationRead,str]:
    """创建邀请。"""

    with session.begin():
        # 同一个空间的成员管理操作，先取得同一把空间锁。
        workspace = workspace_repository.get_workspace_for_update(session, workspace_id=workspace_id)

        if workspace is None or workspace.status != "active":
            raise WorkspaceNotFoundError("工作空间不存在或不可访问")

        # 等待锁结束后再检查权限，避免使用等待前的旧权限。
        manager = require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)

        if data.role == "admin" and manager.role != "owner":
            raise WorkspacePermissionError("只有空间所有者才能邀请管理员")

        email = str(data.email).lower()

        # 对方可以尚未注册，因此查不到用户时仍然允许创建邀请。
        invited_user = user_repository.get_user_by_email(session, email)

        if invited_user is not None:
            membership = workspace_repository.get_active_membership(
                session,
                workspace_id=workspace_id,
                user_id=invited_user.id,
            )

            if membership is not None:
                raise WorkspaceMemberAlreadyExistsError("该用户已经是空间成员")

        token = generate_invitation_token()
        digest = invitation_token_digest(token)

        expires_at = datetime.now(UTC) + timedelta(seconds=get_settings().invitation_ttl_seconds)

        invitation = invitation_repository.create_invitation(
            session,
            workspace_id=workspace_id,
            email=email,
            role=data.role,
            token_digest=digest,
            invited_by=user_id,
            expires_at=expires_at
        )

        result = InvitationRead.model_validate(invitation)

    return result, token


def accept_invitation(session: Session, token: str, *, user_id: UUID) -> InvitationRead:
    """接受邀请，在同一事务中建立成员关系并记录接受时间。"""

    # 原始凭证由 token_urlsafe(32) 生成，长度为 43，字符只能是字母、数字、下划线或横线。
    if len(token) != 43 or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in token):
        raise InvitationInvalidError("邀请已失效")

    digest = invitation_token_digest(token)  # 根据链接中的凭证计算摘要

    with session.begin():
        # 先定位空间，此时还不判断邀请是否有效。
        workspace_id = invitation_repository.get_invitation_workspace_id(session, token_digest=digest)

        if workspace_id is None:
            raise InvitationInvalidError("邀请已失效")

        # 所有相关操作统一先锁空间，避免相反的加锁顺序造成互相等待。
        workspace = workspace_repository.get_workspace_for_update(session, workspace_id=workspace_id)

        if workspace is None or workspace.status != "active":
            raise InvitationInvalidError("邀请已失效")

        # 取得空间锁后，再查询并锁定邀请，读取它的最新状态。
        invitation = invitation_repository.get_invitation_for_update(session, token_digest=digest)

        if invitation is not None and invitation.workspace_id != workspace_id:
            raise InvitationInvalidError("邀请已失效")

        # 在取得锁之后读取时间，避免等待锁期间邀请已过期。
        now = datetime.now(UTC)

        if invitation is None or invitation.accepted_at is not None or invitation.expires_at <= now:
            raise InvitationInvalidError("邀请已失效")

        # 用户编号来自登录身份，邮箱从数据库读取，不使用前端提交的邮箱。
        user = user_repository.get_user_by_id(session, user_id)

        if user is None or user.status != "active" or user.password_hash is None:
            raise AccountUnavailableError("账号当前不允许接受邀请")

        if user.email.lower() != invitation.email.lower():
            raise InvitationEmailMismatchError("请使用受邀邮箱登录后接受邀请")

        # 重新检查邀请人的成员资格，同时确认空间仍处于启用状态。
        inviter = workspace_repository.get_active_membership(
            session,
            workspace_id=invitation.workspace_id,
            user_id=invitation.invited_by,
        )

        if inviter is None or inviter.role not in ("owner", "admin"):
            raise InvitationInvalidError("邀请已失效")

        # 邀请管理员时，邀请人现在也必须仍是所有者。
        if invitation.role == "admin" and inviter.role != "owner":
            raise InvitationInvalidError("邀请已失效")

        # 显式检查数据库中的角色，禁止通过邀请建立所有者身份。
        if invitation.role not in ("admin", "member"):
            raise InvitationInvalidError("邀请已失效")

        member_id = workspace_repository.create_or_restore_member(
            session,
            workspace_id=invitation.workspace_id,
            user_id=user.id,
            role=invitation.role,
        )

        if member_id is None:
            raise WorkspaceMemberAlreadyExistsError("该用户已经是空间成员")

        invitation.accepted_at = now  # 标记邀请已使用
        session.flush()  # 写入接受时间，尚未提交事务

        result = InvitationRead.model_validate(invitation)

    return result  # 成员关系和接受时间一起提交成功后返回

def send_invitation(session: Session, data: InvitationCreate, *, workspace_id: UUID, user_id: UUID) -> InvitationRead:
    """保存邀请后发送邮件，只返回邀请信息。"""

    # 函数成功返回时，邀请记录已经提交到数据库。
    invitation, token = create_invitation(
        session,
        data,
        workspace_id=workspace_id,
        user_id=user_id,
    )

    # 去掉地址末尾的斜杠，避免拼接后出现两个斜杠。
    base_url = str(get_settings().frontend_base_url).rstrip("/")

    # 这是前端确认页面的地址，不是直接执行接受操作的后端接口。
    invitation_url = f"{base_url}/invitations/{token}"

    mailer.send_workspace_invitation(
        str(invitation.email),
        invitation_url=invitation_url,
        expires_at=invitation.expires_at,
    )

    return invitation  # 原始凭证只进入邮件，不放进接口响应