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


class PasswordSetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str = Field(min_length=43, max_length=43)
    password: SecretStr = Field(min_length=8, max_length=20)


class LoginResponse(BaseModel):
    needs_password: bool
    setup_ticket: str | None = None


class CurrentUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    avatar_url: str | None = None
    is_platform_admin: bool = False


class CsrfTokenResponse(BaseModel):
    csrf_token: str


class PasswordCredentialsRequest(LoginCodeRequest):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    password: SecretStr = Field(min_length=8, max_length=20)

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, value: object) -> object:

        if isinstance(value, str):
            return value.strip()
        return value


class PasswordLoginRequest(PasswordCredentialsRequest):
    verification_token: SecretStr | None = Field(default=None, min_length=43, max_length=43)


class PasswordResetRequest(PasswordCredentialsRequest):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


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

    distance: float = Field(ge=0, le=320, allow_inf_nan=False)
    duration_ms: int = Field(ge=0, le=600_000)


class HumanVerifyResponse(BaseModel):
    verification_token: str
    expires_in: int
