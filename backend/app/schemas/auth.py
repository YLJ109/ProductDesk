
from pydantic import BaseModel,ConfigDict,EmailStr,Field,field_validator,SecretStr


class LoginCodeRequest(BaseModel):
    email:EmailStr

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, value: str) -> str:

        normalized = value.lower()

        if len(normalized) > 254:
            raise ValueError("邮箱长度超出限制,不能超过254个字符")

        return normalized

class LoginRequest(LoginCodeRequest):
    code:str = Field(min_length=6,max_length=6,pattern=r"^[0-9]{6}$")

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
