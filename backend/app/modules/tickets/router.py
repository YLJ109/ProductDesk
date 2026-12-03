"""正式工单与草稿入口统一注册。"""

from fastapi import APIRouter

from app.modules.tickets.api.drafts import router as drafts_router
from app.modules.tickets.api.management import router as management_router

router = APIRouter()
router.include_router(drafts_router)
router.include_router(management_router)
