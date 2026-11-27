from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.web.exception_handlers import register_exception_handlers
from app.api.routes.health import router as health_router
from app.api.router import api_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
)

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


def main() -> None:
    """本地开发启动入口。"""
    import uvicorn

    # 使用模块路径加载应用，支持代码修改后自动重启。
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()  # 直接运行模块时启动；被其他模块导入时不启动
