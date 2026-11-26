from fastapi import APIRouter

# 导入产品路由并取别名，避免多个模块的 router 名称混淆。
from app.api.products import router as products_router
from app.api.auth import router as auth_router

# 业务接口的公共前缀。
api_router = APIRouter(prefix="/api/v1")

# 将产品模块接入总路由。
api_router.include_router(products_router)

api_router.include_router(auth_router)