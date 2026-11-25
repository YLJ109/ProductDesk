from fastapi import APIRouter


# Router 管理一组相关接口，本身不是独立应用。
# tags 用于在接口文档中分组。
router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    # 仅判断应用能否响应，不检查数据库等外部依赖。
    return {"status": "ok"}