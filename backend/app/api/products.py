from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app import exceptions as errors
from app.database import get_db
from app.schemas.product import (
    ProductArchive,
    ProductCreate,
    ProductListResponse,
    ProductRead,
    ProductUpdate,
)
from app.services import product as product_service

router = APIRouter(prefix="/products", tags=["产品"])


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED, summary="新增产品")
def create_product(data: ProductCreate, session: Annotated[Session, Depends(get_db)]) -> ProductRead:
    try:
        return product_service.create_product(session, data)
    except errors.ProductSkuConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="产品 SKU 已存在") from exc


@router.get(
    "/{product_id}",
    response_model=ProductRead,
    status_code=status.HTTP_200_OK,
    summary="按 ID 查询产品",
)
def get_product_by_id(product_id: UUID, session: Annotated[Session, Depends(get_db)]) -> ProductRead:
    # product_id 来自 URL 路径，不是 JSON 请求体。
    # FastAPI 根据 UUID 注解完成格式校验和类型转换。
    try:
        # 仅将明确的“产品不存在”转换成 404。
        # 数据库连接故障等其他错误不应伪装成查不到产品。
        return product_service.get_product_by_id(session, product_id)
    except errors.ProductNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="产品不存在") from exc


@router.get("", response_model=ProductListResponse, status_code=status.HTTP_200_OK, summary="分页查询产品列表")
def list_products(
    session: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="每页条数，最多 100")] = 10,
    product_status: Annotated[
        Literal["active", "archived"] | None, Query(description="产品状态；不传则查询全部")
    ] = None,
) -> ProductListResponse:
    return product_service.list_products(session, page=page, page_size=page_size, product_status=product_status)


@router.put("/{product_id}", response_model=ProductRead, status_code=status.HTTP_200_OK, summary="编辑产品")
def update_product(product_id: UUID, data: ProductUpdate, session: Annotated[Session, Depends(get_db)]) -> ProductRead:
    try:
        return product_service.update_product(session, product_id, data)
    except errors.ProductNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="产品不存在") from exc

    except errors.ProductVersionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="产品已被修改，请刷新后重新编辑",
        ) from exc

    except errors.ProductSkuConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="产品编号已存在",
        ) from exc


@router.post(
    "/{product_id}/archive",
    response_model=ProductRead,
    status_code=status.HTTP_200_OK,
    summary="归档产品",
)
def archive_product(
    product_id: UUID, data: ProductArchive, session: Annotated[Session, Depends(get_db)]
) -> ProductRead:
    try:
        return product_service.archive_product(session, product_id, data)

    except errors.ProductNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="产品不存在") from exc

    except errors.ProductVersionConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
