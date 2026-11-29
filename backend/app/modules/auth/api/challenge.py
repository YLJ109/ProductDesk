from fastapi import APIRouter, Depends, Request

from app.common.web.dependencies import RedisDep, require_prelogin_csrf
from app.core.config import get_settings
from app.modules.auth.schemas.auth import (
    HumanChallengeRequest,
    HumanChallengeResponse,
    HumanVerifyRequest,
    HumanVerifyResponse,
)
from app.modules.auth.services import challenge as challenge_service

router = APIRouter()


@router.post(
    "/human/challenge",
    response_model=HumanChallengeResponse,
    dependencies=[Depends(require_prelogin_csrf)],
    summary="获取滑块拼图",
)
def create_human_challenge(client: RedisDep, data: HumanChallengeRequest, request: Request) -> HumanChallengeResponse:
    return challenge_service.create_human_challenge(
        client, str(data.email), request.cookies.get(get_settings().prelogin_cookie_name, "")
    )


@router.post(
    "/human/verify",
    response_model=HumanVerifyResponse,
    dependencies=[Depends(require_prelogin_csrf)],
    summary="校验滑块并签发一次性票据",
)
def verify_human_challenge(client: RedisDep, data: HumanVerifyRequest, request: Request) -> HumanVerifyResponse:
    return challenge_service.verify_human_challenge(
        client, data, request.cookies.get(get_settings().prelogin_cookie_name, "")
    )
