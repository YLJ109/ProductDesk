"""验证自定义环境配置贯穿验证码存储、邮件和 HTTP 响应；不发送真实邮件。"""

from unittest.mock import patch
from uuid import uuid4

from starlette.requests import Request

from app.modules.auth.api.login import request_login_code
from app.common.web.exception_handlers import authentication_error
from app.core.config import get_settings
from app.integrations.email import send_verification_code
from app.modules.auth.exceptions import HumanChallengeRateLimitError
from app.modules.auth.exceptions import LoginCodeCooldownError
from app.core.redis_client import redis_client
from app.modules.auth.repositories import challenges, codes, passwords
from app.modules.auth.schemas.auth import LoginCodeRequest


def main() -> None:
    email = f"settings-{uuid4().hex}@example.com"
    browser = uuid4().hex
    keys = [
        codes.cooldown_key(email),
        codes.challenge_key(email),
        codes.attempts_key(email),
        challenges.human_rate_key("email", email),
        challenges.human_rate_key("browser", browser),
    ]
    overrides = {
        "PRODUCTDESK_AUTH_CODE_TTL_SECONDS": "137",
        "PRODUCTDESK_AUTH_CODE_COOLDOWN_SECONDS": "23",
        "PRODUCTDESK_AUTH_CODE_MAX_ATTEMPTS": "2",
        "PRODUCTDESK_PASSWORD_SETUP_TTL_SECONDS": "89",
        "PRODUCTDESK_HUMAN_RATE_WINDOW_SECONDS": "31",
    }
    try:
        with patch.dict("os.environ", overrides):
            get_settings.cache_clear()
            with patch("app.integrations.email.send_verification_code"):
                result = request_login_code(redis_client, LoginCodeRequest(email=email))
            assert result.cooldown_seconds == 23
            assert 0 < redis_client.ttl(keys[0]) <= 23
            assert 130 < redis_client.ttl(keys[1]) <= 137
            assert codes.verify_code_digest(redis_client, email, "wrong") == "invalid"
            assert codes.verify_code_digest(redis_client, email, "wrong") == "exhausted"
            ticket = passwords.create_setup_ticket(redis_client, uuid4())
            keys.append(passwords.setup_ticket_key(ticket))
            assert 80 < redis_client.ttl(keys[-1]) <= 89
            assert challenges.acquire_human_challenge_slot(redis_client, email, browser, limit=1)
            assert 25 < redis_client.ttl(challenges.human_rate_key("email", email)) <= 31
            request = Request({"type": "http", "path": "/api/v1/auth/code"})
            assert authentication_error(request, LoginCodeCooldownError()).headers["Retry-After"] == "23"
            assert authentication_error(request, HumanChallengeRateLimitError()).headers["Retry-After"] == "31"
            with patch("app.integrations.email.smtplib.SMTP_SSL") as smtp:
                server = smtp.return_value.__enter__.return_value
                server.send_message.return_value = {}
                send_verification_code(email, "123456", purpose="login")
                message = server.send_message.call_args.args[0]
                assert "137 秒" in message.get_content()
            print("PASS: 环境覆盖、Redis 有效期与次数上限、HTTP 等待时间、邮件有效期一致")
    finally:
        redis_client.delete(*keys)
        get_settings.cache_clear()


if __name__ == "__main__":
    main()
