from fastapi import FastAPI
from app.config import get_settings

from app.api.health import router as health_router
from app.api.router import api_router

settings = get_settings()

# 应用实例：后续路由、中间件和生命周期管理都会组装到这里。
# title 会显示在自动生成的接口文档中。
app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
)


# 健康检查保持独立，方便部署时配置探针。
app.include_router(health_router)

# 统一注册业务接口，具体模块不需要重复写 /api/v1。
app.include_router(api_router)
