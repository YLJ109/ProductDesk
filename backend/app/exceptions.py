"""全项目自定义业务异常的唯一声明位置。"""


class BusinessError(Exception):
    """业务异常基类，便于统一识别；不负责发送 HTTP 响应。"""


class LoginCodeInvalidError(BusinessError):
    """验证码错误、过期或已经使用。"""


class LoginCodeCooldownError(BusinessError):
    """同一邮箱仍处于验证码发送冷却期。"""


class AccountUnavailableError(BusinessError):
    """账号被禁用，或不具备正式登录条件。"""


class LoginRequiredError(BusinessError):
    """当前请求缺少有效登录身份。"""


class PasswordSetupTicketError(BusinessError):
    """首次设置密码凭证不存在、过期或已经使用。"""


class PasswordSetupNotAllowedError(BusinessError):
    """账号状态不允许首次设置密码，或密码已经存在。"""


class MailDeliveryError(BusinessError):
    """邮件服务器连接、认证或投递失败。"""


class ProductSkuConflictError(BusinessError):
    """产品编号已经存在。"""


class ProductNotFoundError(BusinessError):
    """产品不存在。"""


class ProductVersionConflictError(BusinessError):
    """产品版本已经变化，拒绝覆盖旧数据。"""


class PasswordLoginInvalidError(BusinessError):
    """邮箱或密码错误，或账号当前不允许密码登录。"""


class HumanVerificationRequiredError(BusinessError):
    """当前密码登录必须先通过人机验证。"""


class HumanChallengeInvalidError(BusinessError):
    """拼图位置不正确、挑战过期或已经使用。"""


class HumanChallengeRateLimitError(BusinessError):
    """短时间内申请了过多滑块挑战。"""


class PasswordPolicyError(BusinessError, ValueError):
    """密码不符合设置规则。"""

class WorkspaceNotFoundError(BusinessError):
    """空间不存在、已归档，或当前用户不是有效成员。"""


class WorkspacePermissionError(BusinessError):
    """当前用户是空间成员，但没有执行此操作的权限。"""

class WorkspaceMemberAlreadyExistsError(BusinessError):
    """受邀用户已经是该空间的有效成员。"""

class InvitationInvalidError(BusinessError):
    """邀请不存在、已过期、已使用，或已不允许接受。"""


class InvitationEmailMismatchError(BusinessError):
    """当前登录用户的邮箱与受邀邮箱不一致。"""

class WorkspaceMemberNotFoundError(BusinessError):
    """目标用户不是该空间的有效成员。"""


class WorkspaceOwnerProtectedError(BusinessError):
    """不允许移除所有者或修改所有者角色。"""