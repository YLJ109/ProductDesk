
from pydantic import BaseModel,ConfigDict,EmailStr,Field,field_validator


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