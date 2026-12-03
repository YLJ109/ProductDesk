import logging
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.router import api_router
from app.common.web.body_limit import RequestBodyLimitMiddleware
from app.common.web.exception_handlers import register_exception_handlers
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id
from app.db import model_registry  # noqa: F401  # 启动时注册全部模型
from app.db.checkpoints import async_checkpointer

settings = get_settings()
configure_logging("api")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时打开检查点连接池，关闭时统一释放。"""
    async with async_checkpointer() as checkpointer:
        app.state.checkpointer = checkpointer
        try:
            yield
        finally:
            del app.state.checkpointer


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
    form_limits={"max_files": 1, "max_fields": 2, "max_part_size": 65536},
)
app.add_middleware(RequestBodyLimitMiddleware, max_bytes=settings.max_request_body_bytes)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.trusted_origins,
    allow_credentials=True,  # 允许携带 Cookie
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
    expose_headers=["Retry-After"],
)

app.include_router(health_router)

app.include_router(api_router)

register_exception_handlers(app)


@app.middleware("http")
async def prevent_auth_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/auth/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def log_request(request: Request, call_next):
    token = request_id.set(uuid4().hex)
    started = perf_counter()
    try:
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        logger.info(
            "http method=%s route=%s status=%s duration_ms=%.1f",
            request.method,
            route,
            response.status_code,
            (perf_counter() - started) * 1000,
        )
        response.headers["X-Request-ID"] = request_id.get()
        return response
    except Exception:
        logger.exception("http request failed method=%s", request.method)
        raise
    finally:
        request_id.reset(token)


def main() -> None:
    """本地开发启动入口。"""
    import uvicorn

    # 使用模块路径加载应用，支持代码修改后自动重启。
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        loop="asyncio:SelectorEventLoop",
        log_config=None,
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()  # 直接运行模块时启动；被其他模块导入时不启动
