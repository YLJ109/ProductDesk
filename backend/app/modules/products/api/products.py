from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.products.schemas.product import (
    ProductArchive,
    ProductCreate,
    ProductListResponse,
    ProductRead,
    ProductSupportInfo,
    ProductUpdate,
)
from app.modules.products.services import product as product_service

# 取得已验证的当前用户，不能由客户端指定操作者。

router = APIRouter(prefix="/workspaces/{workspace_id}/products", tags=["产品"])


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED, summary="新增产品")
def create_product(
    workspace_id: UUID, data: ProductCreate, session: SessionDep, current_user: CurrentUserDep
) -> ProductRead:
    return product_service.create_product(session, data, workspace_id=workspace_id, user_id=current_user.id)


@router.get("/{product_id}", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="按 ID 查询产品")
def get_product_by_id(
    workspace_id: UUID, product_id: UUID, session: SessionDep, current_user: CurrentUserDep
) -> ProductRead:
    return product_service.get_product_by_id(session, product_id, workspace_id=workspace_id, user_id=current_user.id)


@router.get("", response_model=ProductListResponse, status_code=status.HTTP_200_OK, summary="分页查询产品列表")
def list_products(
    workspace_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    q: str = Query("", max_length=100),
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="每页条数，最多 100")] = 10,
    product_status: Annotated[
        Literal["active", "archived"] | None, Query(description="产品状态；不传则查询全部")
    ] = None,
) -> ProductListResponse:
    return product_service.list_products(
        session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        product_status=product_status,
        **({"q": q} if q else {}),
    )


@router.put("/{product_id}", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="编辑产品")
def update_product(
    workspace_id: UUID, product_id: UUID, data: ProductUpdate, session: SessionDep, current_user: CurrentUserDep
) -> ProductRead:
    return product_service.update_product(session, product_id, data, workspace_id=workspace_id, user_id=current_user.id)


@router.post("/{product_id}/archive", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="归档产品")
def archive_product(
    workspace_id: UUID, product_id: UUID, data: ProductArchive, session: SessionDep, current_user: CurrentUserDep
) -> ProductRead:
    return product_service.archive_product(
        session, product_id, data, workspace_id=workspace_id, user_id=current_user.id
    )


@router.get("/{product_id}/support-info", response_model=ProductSupportInfo, summary="产品关联资料与售后单")
def product_support_info(
    workspace_id: UUID,
    product_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    page: int = Query(1, ge=1),
    q: str = Query("", max_length=100),
):
    """只返回当前成员可访问的资料和工单。"""
    response.headers["Cache-Control"] = "no-store"
    return product_service.product_support_info(
        session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        product_id=product_id,
        page=page,
        **({"q": q} if q else {}),
    )
