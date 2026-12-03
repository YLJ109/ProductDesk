from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.query import text_filter
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.schemas.document import DocumentRead
from app.modules.knowledge.services.knowledge_base import list_knowledge_bases
from app.modules.products.exceptions import ProductNotFoundError, ProductSkuConflictError, ProductVersionConflictError
from app.modules.products.repositories import product as product_repository
from app.modules.products.schemas.product import (
    ProductArchive,
    ProductCreate,
    ProductListResponse,
    ProductRead,
    ProductUpdate,
)
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.schemas import TicketDetail
from app.modules.workspaces.repositories.workspace import append_workspace_audit
from app.modules.workspaces.services import workspace as workspace_service  # 空间成员与管理权限检查


@contextmanager
def _sku_conflict() -> Iterator[None]:
    """仅转换空间 SKU 唯一约束冲突，其他数据库错误原样传播。"""
    try:
        yield
    except IntegrityError as exc:
        original = exc.orig
        if isinstance(original, UniqueViolation) and original.diag.constraint_name == "uq_products_workspace_sku":
            raise ProductSkuConflictError("当前空间内产品编号已存在") from exc
        raise


def create_product(session: Session, data: ProductCreate, *, workspace_id: UUID, user_id: UUID) -> ProductRead:
    with _sku_conflict():
        with session.begin():
            # 创建产品前，要求当前用户是空间所有者或管理员。
            workspace_service.require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
            product = product_repository.create_product(
                session, workspace_id=workspace_id, sku=data.sku, name=data.name, description=data.description
            )
            append_workspace_audit(
                session,
                workspace_id=workspace_id,
                actor_id=user_id,
                target_id=product.id,
                action="product.created",
                changes={},
            )
            result = ProductRead.model_validate(product)  # 响应校验失败时回滚。

    return result


def get_product_by_id(session: Session, product_id: UUID, *, workspace_id: UUID, user_id: UUID) -> ProductRead:
    with session.begin():
        # 有效成员可以读取产品；查询必须同时限定空间和产品编号。
        workspace_service.require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        product = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
        if product is None:
            raise ProductNotFoundError("产品不存在")
        result = ProductRead.model_validate(product)
    return result


def list_products(
    session: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    page: int,
    page_size: int,
    product_status: str | None = None,
    q: str = "",
) -> ProductListResponse:
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码必须大于等于 1，每页条数必须在 1～100 之间")
    if product_status not in (None, "active", "archived"):
        raise ValueError("产品状态必须是 active、archived 或 None")

    with session.begin():
        workspace_service.require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        offset = (page - 1) * page_size  # 当前页之前需要跳过的记录数。
        # 列表和总数使用相同的空间、状态条件。
        products = product_repository.list_products(
            session,
            workspace_id=workspace_id,
            offset=offset,
            limit=page_size,
            product_status=product_status,
            **({"q": q} if q else {}),
        )
        total = product_repository.count_products(
            session, workspace_id=workspace_id, product_status=product_status, **({"q": q} if q else {})
        )
        result = ProductListResponse(
            items=[ProductRead.model_validate(product) for product in products],
            total=total,
            page=page,
            page_size=page_size,
        )
    return result


def update_product(
    session: Session, product_id: UUID, data: ProductUpdate, *, workspace_id: UUID, user_id: UUID
) -> ProductRead:
    with _sku_conflict():
        with session.begin():
            workspace_service.require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
            product = product_repository.update_product(
                session,
                workspace_id=workspace_id,
                product_id=product_id,
                expected_version=data.version,
                sku=data.sku,
                name=data.name,
                description=data.description,
            )

            if product is None:
                # 未命中时只查询当前空间，不泄露其他空间的产品。
                existing = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
                if existing is None:
                    raise ProductNotFoundError("产品不存在")
                raise ProductVersionConflictError("产品已被修改，请刷新后重新编辑")

            append_workspace_audit(
                session,
                workspace_id=workspace_id,
                actor_id=user_id,
                target_id=product.id,
                action="product.updated",
                changes={"version": product.version},
            )
            result = ProductRead.model_validate(product)

    return result


def archive_product(
    session: Session, product_id: UUID, data: ProductArchive, *, workspace_id: UUID, user_id: UUID
) -> ProductRead:
    with session.begin():
        workspace_service.require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
        product = product_repository.archive_product(
            session, workspace_id=workspace_id, product_id=product_id, expected_version=data.version
        )

        changed = product is not None
        if product is None:
            existing = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
            if existing is None:
                raise ProductNotFoundError("产品不存在")

            # 先检查版本，防止过期请求被当作成功的重复归档。
            if existing.version != data.version:
                raise ProductVersionConflictError("产品已被修改，请刷新后重新操作")

            if existing.status == "archived":
                product = existing
            else:
                raise ProductVersionConflictError("产品状态已变化，请刷新后重新操作")

        if changed:
            append_workspace_audit(
                session,
                workspace_id=workspace_id,
                actor_id=user_id,
                target_id=product.id,
                action="product.archived",
                changes={"version": product.version},
            )
        result = ProductRead.model_validate(product)
    return result


def search_products(
    session: Session, *, workspace_id: UUID, user_id: UUID, keyword: str, limit: int = 5
) -> list[ProductRead]:
    """检查成员权限，返回匹配的产品。"""
    keyword = keyword.strip()
    if not 1 <= len(keyword) <= 100:
        raise ValueError("关键词长度必须在 1～100 个字符之间")
    if not 1 <= limit <= 10:
        raise ValueError("返回条数必须在 1～10 之间")

    with session.begin():
        workspace_service.require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        products = product_repository.search_products(session, workspace_id=workspace_id, keyword=keyword, limit=limit)
        result = [ProductRead.model_validate(product) for product in products]

    return result


def product_support_info(
    session: Session, *, workspace_id: UUID, user_id: UUID, product_id: UUID, page: int = 1, q: str = ""
):
    """汇总产品资料与可访问工单，分页与计数使用同一权限范围。"""
    with session.begin():
        member = workspace_service.require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        if product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id) is None:
            raise ProductNotFoundError("产品不存在或不可访问")
        bases = list_knowledge_bases(session, workspace_id=workspace_id, user_id=user_id)
        docs = select(Document).where(
            Document.workspace_id == workspace_id,
            Document.deleted_at.is_(None),
            Document.knowledge_base_id.in_([base.id for base in bases]),
            (Document.product_id == product_id) | Document.product_id.is_(None),
        )
        docs = docs.where(text_filter(q, Document.filename, Document.display_name))
        tickets = select(Ticket).where(
            Ticket.workspace_id == workspace_id,
            Ticket.product_id == product_id,
            Ticket.deleted_at.is_(None),
            text_filter(q, Ticket.subject),
        )
        if member.role not in ("owner", "admin"):
            tickets = tickets.where((Ticket.created_by == user_id) | (Ticket.assigned_to == user_id))

        def page_rows(query):
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            model = query.column_descriptions[0]["entity"]
            rows = session.scalars(
                query.order_by(model.created_at.desc(), model.id.desc()).offset((page - 1) * 10).limit(10)
            ).all()
            return total, rows

        doc_total, documents = page_rows(docs)
        ticket_total, records = page_rows(tickets)
        return {
            "bases": bases,
            "documents": [DocumentRead.model_validate(row) for row in documents],
            "document_total": doc_total,
            "tickets": [TicketDetail.model_validate(row) for row in records],
            "ticket_total": ticket_total,
            "page": page,
            "page_size": 10,
        }
