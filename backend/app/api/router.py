from fastapi import APIRouter, Depends

from app.api.auth import router as auth_router
from app.api.dependencies import require_current_user
from app.api.products import router as products_router

api_router = APIRouter(prefix="/api/v1")

# 【修改】统一保护所有产品接口。
# dependencies（依赖列表）：产品接口执行前，先执行 require_current_user。
# Depends 中传函数本身，不写 require_current_user()。
api_router.include_router(products_router, dependencies=[Depends(require_current_user)])

# 认证接口包含登录前的操作，不统一要求已经登录。
api_router.include_router(auth_router)