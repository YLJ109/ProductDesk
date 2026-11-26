"""认证业务流程的统一入口，建议学习时先读本文件。

1. request_login_code：申请验证码。
2. prepare_email_login：验证邮箱，查找或自动创建账号。
3. complete_password_setup：首次保存密码。
4. issue_login_session：为已具备登录条件的账号签发会话。
5. get_current_user：验证会话并读取当前用户。

Service 安排流程并管理数据库事务；底层计算、发信和 Redis 命令由其他层执行。
"""

from dataclasses import dataclass
from secrets import token_urlsafe
from uuid import UUID

from redis import Redis
from sqlalchemy.orm import Session

from app import exceptions as errors
from app.config import get_settings
from app.core import human_challenge, mailer, security
from app.repositories import auth as auth_repository
from app.repositories import user as user_repository
from app.schemas.auth import (
    CurrentUserResponse,
    HumanChallengeResponse,
    HumanVerifyRequest,
    HumanVerifyResponse,
    LoginCodeRequest,
    LoginRequest,
    PasswordLoginRequest,
    PasswordResetRequest,  # 【新增】邮箱、重置验证码、新密码。
)

# 仅用于不存在账号时执行一次真实密码哈希校验。
# 这是占位哈希，不对应任何用户，不能用于取得登录资格。
# 每个进程加载模块时计算一次，不在每次请求中重新生成。
_DUMMY_PASSWORD_HASH = security.hash_password("Dummy-login-2026!")


@dataclass(frozen=True)
class EmailLoginPreparation:
    user_id: UUID
    needs_password: bool
    setup_ticket: str | None


# 一、申请登录验证码：冷却 → 生成 → 保存摘要 → 发邮件


# 【修改】统一申请邮箱验证码，调用方必须明确指定用途。
def request_email_code(client: Redis, data: LoginCodeRequest, *, purpose: auth_repository.CodePurpose) -> None:
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    email = str(data.email)

    # 登录和重置共用邮箱发送冷却，避免切换用途绕过发送限制。
    token = auth_repository.acquire_send_slot(client, email, cooldown_seconds=60)

    if token is None:
        raise errors.LoginCodeCooldownError("验证码申请过于频繁，请稍后重试")

    code = security.generate_code()

    # 同一邮箱、同一数字，用途不同，摘要也不同。
    digest = security.code_digest(email, code, purpose=purpose)

    # Redis 键同样区分用途，登录验证码和重置验证码分开保存。
    auth_repository.save_code_digest(
        client,
        email,
        digest,
        ttl_seconds=300,
        purpose=purpose,
    )

    try:
        mailer.send_verification_code(email, code, purpose=purpose)

    except errors.MailDeliveryError:
        # 邮件失败只清理本用途、本轮摘要，不删除其他用途的验证码。
        auth_repository.discard_code_digest(
            client,
            email,
            digest,
            purpose=purpose,
        )
        raise


# 二、核验指定用途的验证码，成功后立即消耗


def verify_code(client: Redis, data: LoginRequest, *, purpose: auth_repository.CodePurpose = "login") -> str:
    """核验指定用途验证码；成功返回规范化邮箱，失败抛业务异常。"""
    email = str(data.email)

    candidate_digest = security.code_digest(email, data.code, purpose=purpose)

    result = auth_repository.verify_code_digest(
        client,
        email,
        candidate_digest,
        purpose=purpose,
    )

    if result != "ok":
        raise errors.LoginCodeInvalidError("验证码错误或已失效，请重新获取验证码")

    return email


# 三、验证码登录：查找或自动创建用户，判断是否需要设置密码


def prepare_email_login(session: Session, client: Redis, data: LoginRequest) -> EmailLoginPreparation:
    """邮箱验证后查找或创建账号；返回用户 ID 和是否需要设置密码。"""
    email = verify_code(client, data, purpose="login")

    with session.begin():
        user = user_repository.get_or_create_email_user(session, email)

        if user.status != "active":
            raise errors.AccountUnavailableError("账号状态不允许登录")

        user_id = user.id
        needs_password = user.password_hash is None

    setup_ticket = None

    if needs_password:
        setup_ticket = auth_repository.create_setup_ticket(client, user_id, ttl_seconds=300)

    return EmailLoginPreparation(user_id, needs_password, setup_ticket)


# 四、首次设置密码：验证凭证 → 计算密码哈希 → 条件更新用户


def complete_password_setup(session: Session, client: Redis, ticket: str, password: str) -> UUID:
    """凭证绑定用户；仅允许正常且没有密码的账号首次保存密码哈希。"""
    if not security.is_password_valid(password):
        raise ValueError("密码须为 8~20位,且至少包含英文字母或英文符号")

    user_id = auth_repository.consume_setup_ticket(client, ticket)

    if user_id is None:
        raise errors.PasswordSetupTicketError("设置密码凭证已失效,请重新验证邮箱")

    password_hash = security.hash_password(password)

    with session.begin():
        updated_id = user_repository.set_initial_password(session, user_id, password_hash)

        if updated_id is None:
            raise errors.PasswordSetupNotAllowedError("账号当前状态不允许首次设置密码，请重新登录")

    # 离开事务且提交成功后，才返回用户 ID。
    return updated_id


# 五、签发正式会话：再次检查账号状态和密码是否存在


def issue_login_session(session: Session, client: Redis, user_id: UUID) -> str:
    """读取账号当前会话版本，返回应交给浏览器 Cookie 的随机凭证。"""
    with session.begin():
        user = user_repository.get_user_by_id(session, user_id)

        # 只有正常且已经设置密码的账号，才能取得正式会话。
        if user is None or user.status != "active" or user.password_hash is None:
            raise errors.AccountUnavailableError("账号当前无法登录")

        session_version = user.session_version

    # 数据库事务结束后，再向 Redis 写入登录会话。
    # 返回的是原始随机凭证，接口层随后把它写入 Cookie。
    return auth_repository.create_session(
        client,
        user_id,
        session_version,
        ttl_seconds=get_settings().session_ttl_seconds,
    )


# 六、查询当前用户：检查 Redis 会话、账号状态和会话版本


def get_current_user(session: Session, client: Redis, token: str) -> CurrentUserResponse:
    """检查凭证、账号和版本；只返回 ID、邮箱，不返回密码哈希。"""
    stored = auth_repository.get_session(client, token)

    if stored is None:
        raise errors.LoginRequiredError("请先登录,或重新登录")

    with session.begin():
        user = user_repository.get_user_by_id(session, stored.user_id)

        if user is None or user.status != "active" or user.password_hash is None:
            raise errors.LoginRequiredError("登录状态已失效,或重新登录")

        if user.session_version != stored.session_version:
            raise errors.LoginRequiredError("登录状态已失效,或重新登录")

        return CurrentUserResponse.model_validate(user)


# 七、取得当前登录会话的 CSRF Token。
def get_csrf_token(session: Session, client: Redis, token: str) -> str:
    # session：本次请求使用的 SQLAlchemy 数据库会话。
    # client：Redis 客户端。
    # token：浏览器 Cookie 中的登录凭证，不是 CSRF Token。

    # 复用现有身份检查。
    # 除了 Redis 会话存在，还要求用户正常、已设置密码、会话版本有效。
    # 验证失败会抛出 LoginRequiredError，后面的代码不会继续执行。
    get_current_user(session, client, token)

    # 身份检查成功后，读取该登录会话已有的防伪令牌。
    # 不重新生成，保证多个页面使用同一会话时不会互相覆盖。
    stored = auth_repository.get_session(client, token)

    # 两次读取之间，会话仍可能被撤销或过期。
    # 因此再次检查，避免访问 None.csrf_token。
    if stored is None:
        raise errors.LoginRequiredError("登录状态已失效，请重新登录")

    return stored.csrf_token


# 密码登录：验证已有账号，成功返回用户 ID。
def authenticate_password(
    session: Session, client: Redis, data: PasswordLoginRequest, *, prelogin_token: str = ""
) -> UUID:
    settings = get_settings()
    email = str(data.email)

    # 先检查失败次数。达到限制后，不再继续猜测密码。
    failures = auth_repository.get_password_failures(client, email)

    verified = False
    if data.verification_token is not None:
        # 即使失败计数刚好过期，提交的票据仍要验证并消费。
        if auth_repository.get_prelogin_csrf(client, prelogin_token) is None:
            raise errors.HumanVerificationRequiredError("预登录状态已失效，请重新验证")
        binding = auth_repository.human_binding(email, prelogin_token)
        verified = auth_repository.consume_human_ticket(client, data.verification_token.get_secret_value(), binding)
        if not verified:
            raise errors.HumanVerificationRequiredError("验证凭证已失效，请重新验证")

    if failures >= settings.password_failure_limit and not verified:
        raise errors.HumanVerificationRequiredError("请先完成人机验证")

    # 只查询已有用户，不调用自动注册函数。
    with session.begin():
        user = user_repository.get_user_by_email(session, email)

        # 提取校验需要的数据；离开事务后再进行耗时的密码计算。
        user_id = user.id if user is not None else None
        stored_hash = user.password_hash if user is not None else None
        is_active = user is not None and user.status == "active"

    # 不存在账号或尚未设置密码时，也执行一次哈希校验，
    # 减少“立即返回”和“计算密码”之间明显的耗时差异。
    hash_to_check = stored_hash if stored_hash is not None else _DUMMY_PASSWORD_HASH

    password_matches = security.verify_password(
        data.password.get_secret_value(),
        hash_to_check,
    )

    # 占位哈希匹配也不能登录：必须存在真实、正常且已设置密码的用户。
    if user_id is None or stored_hash is None or not is_active or not password_matches:
        attempts = auth_repository.record_password_failure(
            client,
            email,
            ttl_seconds=settings.password_failure_ttl_seconds,
        )

        # 第三次失败时就告诉前端：后续尝试需要人机验证。
        if attempts >= settings.password_failure_limit:
            raise errors.HumanVerificationRequiredError("请先完成人机验证")

        raise errors.PasswordLoginInvalidError("邮箱或密码错误")

    # 密码登录成功，清除本邮箱在当前窗口内的失败记录。
    auth_repository.clear_password_failures(client, email)

    return user_id


def create_human_challenge(client: Redis, email: str, prelogin_token: str) -> HumanChallengeResponse:
    settings = get_settings()
    if auth_repository.get_prelogin_csrf(client, prelogin_token) is None:
        raise errors.HumanChallengeInvalidError("登录页面已过期，请刷新后重试")
    if not auth_repository.acquire_human_challenge_slot(
        client, email, prelogin_token, limit=settings.human_challenge_rate_limit
    ):
        raise errors.HumanChallengeRateLimitError("验证请求过于频繁，请稍后重试")
    public, target = human_challenge.create_puzzle()
    challenge_id = token_urlsafe(32)
    binding = auth_repository.human_binding(email, prelogin_token)
    auth_repository.save_human_challenge(
        client, binding, challenge_id, target, ttl_seconds=settings.human_challenge_ttl_seconds
    )
    return HumanChallengeResponse(challenge_id=challenge_id, expires_in=settings.human_challenge_ttl_seconds, **public)


def verify_human_challenge(client: Redis, data: HumanVerifyRequest, prelogin_token: str) -> HumanVerifyResponse:
    settings = get_settings()
    if auth_repository.get_prelogin_csrf(client, prelogin_token) is None:
        raise errors.HumanChallengeInvalidError("登录页面已过期，请刷新后重试")
    binding = auth_repository.human_binding(str(data.email), prelogin_token)
    ticket = token_urlsafe(32)
    result = auth_repository.verify_human_challenge(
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
        raise errors.HumanChallengeInvalidError(messages.get(result, "拼图未对齐，请重新拖动"))
    return HumanVerifyResponse(verification_token=ticket, expires_in=settings.human_ticket_ttl_seconds)


# 【新增】通过重置用途的邮箱验证码修改密码。
# 成功后不自动登录，用户使用新密码重新登录。
def reset_password(session: Session, client: Redis, data: PasswordResetRequest) -> None:
    password = data.password.get_secret_value()

    # 先检查新密码规则，格式错误时不消耗验证码。
    if not security.is_password_valid(password):
        raise ValueError("密码须为 8～20 位，且至少包含一个英文字母或英文符号")

    # 复用验证码请求结构，只传邮箱和验证码，不传密码。
    verification = LoginRequest(
        email=data.email,
        code=data.code,
    )

    # purpose（用途）必须明确指定为 reset_password。
    # 登录验证码无法代替重置验证码；验证成功后验证码立即被消耗。
    email = verify_code(client, verification, purpose="reset_password")

    # 验证成功后再计算新密码哈希；数据库不保存密码原文。
    password_hash = security.hash_password(password)

    # 密码更新和会话版本加一，在同一个数据库事务中完成。
    with session.begin():
        updated_id = user_repository.reset_password_by_email(
            session,
            email,
            password_hash,
        )

        # 不存在或已禁用的账号不允许更新，更不会自动注册。
        if updated_id is None:
            raise errors.AccountUnavailableError("账号当前无法重置密码")

    # 数据库提交成功后，再清除密码登录的失败计数。
    # 用户找回账号后，可以直接使用新密码尝试登录。
    auth_repository.clear_password_failures(client, email)
