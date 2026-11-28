from app.common.exceptions.base import BusinessError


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
