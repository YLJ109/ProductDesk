from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class LoginCodeRequest(BaseModel):
    email: EmailStr

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, value: str) -> str:

        normalized = value.lower()

        if len(normalized) > 254:
            raise ValueError("邮箱长度超出限制,不能超过254个字符")

        return normalized


class LoginRequest(LoginCodeRequest):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class LoginCodeResponse(BaseModel):
    message: str
    cooldown_seconds: int


# 首次设置密码请求。
# 不继承 LoginCodeRequest，避免它的去空格配置改变密码。
class PasswordSetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str = Field(min_length=43, max_length=43)
    password: SecretStr = Field(min_length=8, max_length=20)


# 验证码登录或设置密码后的响应。
class LoginResponse(BaseModel):
    needs_password: bool
    setup_ticket: str | None = None


# 当前用户的响应，只公开 ID 和邮箱。
class CurrentUserResponse(BaseModel):
    # 允许从 User 模型对象的属性读取数据。
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr


# CSRF Token 的响应结构。
# 只返回防伪令牌，不返回登录 Cookie 中的会话凭证。
class CsrfTokenResponse(BaseModel):
    # csrf_token：与当前登录会话绑定的随机字符串。
    csrf_token: str


# 邮箱＋密码登录请求。
# 继承已有邮箱校验与小写标准化，不包含验证码 code 字段。
class PasswordCredentialsRequest(LoginCodeRequest):
    # 覆盖父类配置：密码不能自动去除首尾空格。
    # extra="forbid"：拒绝前端传入未声明的字段。
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=False,
    )

    # SecretStr：常规打印对象时隐藏密码。
    # 实际校验密码时，使用 get_secret_value() 取得原文。
    password: SecretStr = Field(min_length=8, max_length=20)

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, value: object) -> object:
        # before（校验前）：在 EmailStr 检查邮箱格式之前执行。
        # 只清除邮箱首尾空格，不改变密码。
        if isinstance(value, str):
            return value.strip()
        return value


class PasswordLoginRequest(PasswordCredentialsRequest):
    # 后端签发的一次性票据；前端布尔值不能代替。
    verification_token: SecretStr | None = Field(default=None, min_length=43, max_length=43)


# 通过邮箱验证码重置密码。
# 继承邮箱和密码字段：
# 邮箱清理空格并转小写；密码保留原始输入，长度为 8～20 位。
class PasswordResetRequest(PasswordCredentialsRequest):
    # code（验证码）：只能是六位 ASCII 数字。
    # 登录验证码与重置验证码是否混用，由业务层按用途区分。
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


# 重置成功只返回提示，不自动签发登录会话。
class PasswordResetResponse(BaseModel):
    message: str


class HumanChallengeRequest(LoginCodeRequest):
    pass


class HumanChallengeResponse(BaseModel):
    challenge_id: str
    background_image: str
    piece_image: str
    image_width: int
    image_height: int
    piece_width: int
    piece_top: int
    expires_in: int


class HumanVerifyRequest(LoginCodeRequest):
    challenge_id: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")
    # 使用原图坐标，不使用客户端缩放后的 CSS 像素；禁止 NaN 和无穷值。
    distance: float = Field(ge=0, le=320, allow_inf_nan=False)
    duration_ms: int = Field(ge=0, le=600_000)


class HumanVerifyResponse(BaseModel):
    verification_token: str
    expires_in: int
