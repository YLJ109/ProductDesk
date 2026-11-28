from app.common.exceptions.base import BusinessError


class WorkspaceNotFoundError(BusinessError):
    """空间不存在、已归档，或当前用户不是有效成员。"""


class WorkspacePermissionError(BusinessError):
    """当前用户是空间成员，但没有执行此操作的权限。"""


class WorkspaceMemberAlreadyExistsError(BusinessError):
    """受邀用户已经是该空间的有效成员。"""


class WorkspaceMemberNotFoundError(BusinessError):
    """目标用户不是该空间的有效成员。"""


class WorkspaceOwnerProtectedError(BusinessError):
    """不允许移除所有者或修改所有者角色。"""


class InvitationInvalidError(BusinessError):
    """邀请不存在、已过期、已使用，或已不允许接受。"""


class InvitationEmailMismatchError(BusinessError):
    """当前登录用户的邮箱与受邀邮箱不一致。"""
