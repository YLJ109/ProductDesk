"""平台模型配置、凭据加密与每轮运行时快照，不修改环境文件。"""

import asyncio
from contextvars import ContextVar
from dataclasses import dataclass
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken
from openai import AsyncOpenAI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.prompts import get_prompt
from app.db.session import SessionLocal
from app.modules.platform import repository
from app.modules.platform.models import ModelConfiguration, PlatformAuditLog
from app.modules.platform.schemas import (
    ModelConfigurationRead,
    ModelConfigurationWrite,
    ModelConnection,
    ModelConnectionRead,
    ModelConnectionTest,
    ModelConnectionWrite,
)


@dataclass(frozen=True)
class RuntimeModel:
    """一次生成期间固定的连接参数；SecretStr 阻止意外日志泄密。"""

    provider: str
    connection: ModelConnection
    api_key: SecretStr
    version: int
    source: str


current_model: ContextVar[RuntimeModel | None] = ContextVar("runtime_model", default=None)


def allowed_hosts() -> list[str]:
    """允许已有 env 连接及部署者声明的主机，不接受前端扩大允许列表。"""
    settings = get_settings()
    hosts = {value.lower().strip() for value in settings.model_endpoint_allowed_hosts}
    for url in (settings.llm_api_base, settings.ollama_api_base):
        if url:
            hosts.add(urlsplit(str(url)).hostname or "")
    return sorted(host for host in hosts if host)


def validate_connection(connection: ModelConnection, provider: str, *, active: bool) -> None:
    """限制连接协议与主机，禁止 URL 内凭据、查询参数和重定向代理入口。"""
    if not connection.base_url and not active:
        return
    try:
        url = urlsplit(connection.base_url)
        valid_port = url.port is None or 1 <= url.port <= 65535
    except ValueError:
        raise ValueError("模型接口地址格式不正确") from None
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or not valid_port
    ):
        raise ValueError("接口地址必须为无凭据、无查询参数的 HTTP/HTTPS 地址")
    if url.hostname.lower() not in allowed_hosts():
        raise ValueError("接口主机未获部署允许，请先配置 MODEL_ENDPOINT_ALLOWED_HOSTS")
    if provider == "bailian" and url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("云端接口必须使用 HTTPS")
    if active and not connection.model:
        raise ValueError("启用连接前请填写模型名称")


def _cipher() -> Fernet:
    """加密主密钥仅从部署配置读取，不保存在数据库。"""
    try:
        return Fernet(get_settings().model_config_encryption_key.get_secret_value().encode())
    except (ValueError, TypeError):
        raise ValueError("MODEL_CONFIG_ENCRYPTION_KEY 未配置或格式无效") from None


def _decode(value: str | None, fallback: str) -> str:
    if value is None:
        return fallback
    try:
        return _cipher().decrypt(value.encode()).decode()
    except (InvalidToken, UnicodeError):
        raise ValueError("模型凭据无法解密，请核对部署加密密钥") from None


def _state(row: ModelConfiguration | None):
    """组合环境初值与数据库覆盖，不把敏感字段混入公开配置。"""
    settings = get_settings()
    config = (
        row.configuration
        if row
        else {
            "active_provider": settings.llm_provider,
            "cloud": ModelConnection(
                base_url=str(settings.llm_api_base or ""),
                model=settings.llm_model,
                timeout_seconds=settings.llm_timeout_seconds,
                max_tokens=settings.llm_max_tokens,
                stream_usage=settings.llm_stream_usage,
            ).model_dump(),
            "local": ModelConnection(
                base_url=str(settings.ollama_api_base),
                model=settings.ollama_model,
                timeout_seconds=min(settings.ollama_timeout_seconds, 600),
                max_tokens=settings.llm_max_tokens,
                stream_usage=settings.ollama_stream_usage,
            ).model_dump(),
        }
    )
    cloud_key = _decode(row.cloud_secret if row else None, settings.llm_api_key.get_secret_value())
    local_key = _decode(row.local_secret if row else None, settings.ollama_api_key.get_secret_value())
    public = ModelConfigurationRead(
        version=row.version if row else 0,
        active_provider=config["active_provider"],
        cloud=ModelConnectionRead(**config["cloud"], has_api_key=bool(cloud_key)),
        local=ModelConnectionRead(**config["local"], has_api_key=bool(local_key)),
        allowed_hosts=allowed_hosts(),
        source="database" if row else "environment",
    )
    return public, cloud_key, local_key


def read_configuration(session: Session) -> ModelConfigurationRead:
    """返回白名单配置，不回显密钥及加密文本。"""
    with session.begin():
        return _state(repository.get_model_configuration(session))[0]


def environment_runtime() -> RuntimeModel:
    """无数据库覆盖时的初始配置，也用于离线模型夹具。"""
    public, cloud_key, local_key = _state(None)
    return _runtime(public, cloud_key, local_key)


def _runtime(public: ModelConfigurationRead, cloud_key: str, local_key: str) -> RuntimeModel:
    cloud = public.active_provider == "bailian"
    connection = public.cloud if cloud else public.local
    return RuntimeModel(
        public.active_provider,
        ModelConnection(**connection.model_dump(exclude={"has_api_key"})),
        SecretStr(cloud_key if cloud else local_key),
        public.version,
        public.source,
    )


def load_runtime_model(session: Session | None = None) -> RuntimeModel:
    """每轮只读取一次配置；独立调用也读取数据库当前版本。"""
    if current_model.get() is not None:
        return current_model.get()
    if session is None:
        with SessionLocal() as own_session:
            return load_runtime_model(own_session)
    with session.begin():
        return _runtime(*_state(repository.get_model_configuration(session)))


def _connection(write: ModelConnectionWrite) -> ModelConnection:
    return ModelConnection.model_validate(write.model_dump(include=set(ModelConnection.model_fields)))


def _updated_key(write: ModelConnectionWrite, previous: str) -> str:
    candidate = write.api_key.get_secret_value() if write.api_key else ""
    if write.clear_api_key and candidate:
        raise ValueError("不能同时填写和清除密钥")
    return "" if write.clear_api_key else candidate or previous


def save_configuration(session: Session, actor_id: UUID, payload: ModelConfigurationWrite) -> ModelConfigurationRead:
    """授权、版本、密钥与审计同事务提交，不吞并发覆盖。"""
    with session.begin():
        actor = repository.get_user(session, actor_id, lock=True)
        if actor is None or actor.status != "active" or not actor.is_platform_admin:
            raise PermissionError("需要平台管理员权限")
        row = repository.get_model_configuration(session, lock=True)
        previous, old_cloud_key, old_local_key = _state(row)
        if previous.version != payload.expected_version:
            raise RuntimeError("模型配置已变化，请刷新后重新编辑")
        cloud, local = _connection(payload.cloud), _connection(payload.local)
        validate_connection(cloud, "bailian", active=payload.active_provider == "bailian")
        validate_connection(local, "ollama", active=payload.active_provider == "ollama")
        cloud_key = _updated_key(payload.cloud, old_cloud_key)
        _updated_key(payload.local, old_local_key)
        if payload.active_provider == "bailian" and not cloud_key:
            raise ValueError("云端连接需要 API 密钥")
        if row is None:
            row = ModelConfiguration(id=1, version=0, updated_by=actor_id, configuration={})
            session.add(row)
        for target, write in (("cloud_secret", payload.cloud), ("local_secret", payload.local)):
            if write.clear_api_key or (write.api_key and write.api_key.get_secret_value()):
                value = "" if write.clear_api_key else write.api_key.get_secret_value()
                setattr(row, target, _cipher().encrypt(value.encode()).decode())
        row.configuration = {
            "active_provider": payload.active_provider,
            "cloud": cloud.model_dump(),
            "local": local.model_dump(),
        }
        row.version += 1
        row.updated_by = actor_id
        repository.save_audit(
            session,
            PlatformAuditLog(
                actor_id=actor_id,
                target_user_id=actor_id,
                action="model.configuration",
                reason=payload.reason,
                changes={
                    "version": {"before": previous.version, "after": row.version},
                    "active_provider": payload.active_provider,
                    "cloud_model": cloud.model,
                    "local_model": local.model,
                },
            ),
        )
        return _state(row)[0]


def prepare_test(session: Session, payload: ModelConnectionTest) -> RuntimeModel:
    """测试未保存连接时可沿用已有密钥，不保存配置。"""
    with session.begin():
        public, cloud_key, local_key = _state(repository.get_model_configuration(session))
    connection = _connection(payload.connection)
    validate_connection(connection, payload.provider, active=True)
    key = _updated_key(payload.connection, cloud_key if payload.provider == "bailian" else local_key)
    if payload.provider == "bailian" and not key:
        raise ValueError("请填写云端 API 密钥")
    return RuntimeModel(payload.provider, connection, SecretStr(key), public.version, "test")


async def test_connection(runtime: RuntimeModel) -> dict:
    """固定短提示、八输出 token、十二秒总时限；错误不含供应商原文。"""
    started = perf_counter()
    try:
        async with asyncio.timeout(12), httpx.AsyncClient(follow_redirects=False, trust_env=False, timeout=8) as client:
            model = AsyncOpenAI(
                base_url=runtime.connection.base_url,
                api_key=runtime.api_key.get_secret_value() or "ollama",
                http_client=client,
                max_retries=0,
                timeout=8,
            )
            await model.chat.completions.create(
                model=runtime.connection.model,
                messages=[{"role": "user", "content": get_prompt("model_probe")}],
                max_tokens=8,
            )
        ok = True
    except Exception:
        ok = False
    return {
        "ok": ok,
        "duration_ms": round((perf_counter() - started) * 1000),
        "message": "连接成功，模型可响应" if ok else "连接失败，请检查地址、模型名称和凭据",
    }
