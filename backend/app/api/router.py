from fastapi import APIRouter


# 作为业务接口的统一入口。
# 后续产品、知识库、售后等路由都会注册到这里。
api_router = APIRouter(prefix="/api/v1")