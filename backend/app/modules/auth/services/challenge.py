"""人机验证挑战与票据签发。"""

from secrets import token_urlsafe

from redis import Redis

from app.modules.auth.exceptions import HumanChallengeInvalidError
from app.modules.auth.exceptions import HumanChallengeRateLimitError
from app.core.config import get_settings
from app.common.utils import human_challenge
from app.modules.auth.repositories import challenges as challenges_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.auth.schemas.auth import (
    HumanChallengeResponse,
    HumanVerifyRequest,
    HumanVerifyResponse,
)


def create_human_challenge(client: Redis, email: str, prelogin_token: str) -> HumanChallengeResponse:
    settings = get_settings()
    if sessions_repository.get_prelogin_csrf(client, prelogin_token) is None:
        raise HumanChallengeInvalidError("登录页面已过期，请刷新后重试")
    if not challenges_repository.acquire_human_challenge_slot(
        client,
        email,
        prelogin_token,
        limit=settings.human_challenge_rate_limit,
        window_seconds=settings.human_rate_window_seconds,
    ):
        raise HumanChallengeRateLimitError("验证请求过于频繁，请稍后重试")
    public, target = human_challenge.create_puzzle()
    challenge_id = token_urlsafe(32)
    binding = challenges_repository.human_binding(email, prelogin_token)
    challenges_repository.save_human_challenge(
        client, binding, challenge_id, target, ttl_seconds=settings.human_challenge_ttl_seconds
    )
    return HumanChallengeResponse(challenge_id=challenge_id, expires_in=settings.human_challenge_ttl_seconds, **public)


def verify_human_challenge(client: Redis, data: HumanVerifyRequest, prelogin_token: str) -> HumanVerifyResponse:
    settings = get_settings()
    if sessions_repository.get_prelogin_csrf(client, prelogin_token) is None:
        raise HumanChallengeInvalidError("登录页面已过期，请刷新后重试")
    binding = challenges_repository.human_binding(str(data.email), prelogin_token)
    ticket = token_urlsafe(32)
    result = challenges_repository.verify_human_challenge(
        client,
        binding,
        data.challenge_id,
        data.distance,
        data.duration_ms,
        ticket,
        tolerance=settings.human_tolerance_px,
        min_duration_ms=settings.human_min_duration_ms,
        max_attempts=settings.human_max_attempts,
        ticket_ttl_seconds=settings.human_ticket_ttl_seconds,
    )
    if result != "ok":
        messages = {"expired": "验证已过期，请重新获取拼图", "exhausted": "验证次数已用完，请重新获取拼图"}
        raise HumanChallengeInvalidError(messages.get(result, "拼图未对齐，请重新拖动"))
    return HumanVerifyResponse(verification_token=ticket, expires_in=settings.human_ticket_ttl_seconds)
