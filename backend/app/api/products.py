from typing import Annotated

from fastapi import APIRouter,Depends,HTTPException,status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.product import ProductCreate,ProductRead
from app.services import product as product_service

router = APIRouter(prefix="/products",tags=["产品"])

@router.post("",
             response_model=ProductRead,
             status_code=status.HTTP_201_CREATED,
             summary="新增产品"
             )
def create_product(
        data:ProductCreate,
        session:Annotated[Session,Depends(get_db)]
) -> ProductRead:
    try:
        return product_service.create_product(session,data)
    except product_service.ProductSkuConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT,detail="产品 SKU 已存在") from exc