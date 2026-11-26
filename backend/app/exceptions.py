"""全项目自定义业务异常的唯一声明位置。

业务层抛出这些异常表达失败原因；API 层决定对应的 HTTP 状态码和提示。
Python 自带的 ValueError，以及 Redis、SQLAlchemy 的第三方异常，继续由原库提供。
"""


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


# 【新增】账号不存在、没有密码、密码错误等，使用统一登录失败结果。
class PasswordLoginInvalidError(BusinessError):
    """邮箱或密码错误，或账号当前不允许密码登录。"""


# 【新增】达到失败次数限制，需要先完成人机验证。
class HumanVerificationRequiredError(BusinessError):
    """当前密码登录必须先通过人机验证。"""


class HumanChallengeInvalidError(BusinessError):
    """拼图位置不正确、挑战过期或已经使用。"""


class HumanChallengeRateLimitError(BusinessError):
    """短时间内申请了过多滑块挑战。"""
