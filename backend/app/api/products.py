from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.dependencies import SessionDep
from app.schemas.product import ProductArchive, ProductCreate, ProductListResponse, ProductRead, ProductUpdate
from app.services import product as product_service

router = APIRouter(prefix="/products", tags=["产品"])


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED, summary="新增产品")
def create_product(data: ProductCreate, session: SessionDep) -> ProductRead:
    return product_service.create_product(session, data)


@router.get("/{product_id}", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="按 ID 查询产品")
def get_product_by_id(product_id: UUID, session: SessionDep) -> ProductRead:
    return product_service.get_product_by_id(session, product_id)


@router.get("", response_model=ProductListResponse, status_code=status.HTTP_200_OK, summary="分页查询产品列表")
def list_products(
    session: SessionDep,
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="每页条数，最多 100")] = 10,
    product_status: Annotated[
        Literal["active", "archived"] | None, Query(description="产品状态；不传则查询全部")
    ] = None,
) -> ProductListResponse:
    return product_service.list_products(session, page=page, page_size=page_size, product_status=product_status)


@router.put("/{product_id}", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="编辑产品")
def update_product(product_id: UUID, data: ProductUpdate, session: SessionDep) -> ProductRead:
    return product_service.update_product(session, product_id, data)


@router.post("/{product_id}/archive", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="归档产品")
def archive_product(product_id: UUID, data: ProductArchive, session: SessionDep) -> ProductRead:
    return product_service.archive_product(session, product_id, data)
