from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.knowledge.exceptions import DocumentNotFoundError
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.services.knowledge_base import require_readable_knowledge_base
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.repositories import product as product_repository
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketDraftCreate, TicketDraftSaved

DRAFT_TTL_MINUTES = 30  # TTL：有效时长，单位为分钟


def save_ticket_draft(
    session: Session, data: TicketDraftCreate, *, workspace_id: UUID, user_id: UUID, knowledge_base_id: UUID
) -> TicketDraftSaved:
    """校验并保存草稿，不创建售后单。"""
    parent_ids = list(dict.fromkeys(data.evidence_ids))  # 去重，保留原顺序

    # 本函数统一管理事务，调用它之前不要再开启 session.begin()。
    with session.begin():
        # 同时检查空间成员身份与知识库可见范围。
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )

        # 使用 Repository 查询，避免调用内部另开事务的产品 Service。
        product = product_repository.get_product_by_id(session, data.product_id, workspace_id=workspace_id)
        if product is None:
            raise ProductNotFoundError("产品不存在或不可访问")

        # 依据必须属于当前知识库，并且仍是已发布的生效版本。
        parents = document_repository.get_parent_chunks(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, parent_ids=parent_ids
        )
        if {parent.id for parent in parents} != set(parent_ids):
            raise DocumentNotFoundError("部分参考依据已失效或不可访问")

        record = TicketDraft(
            workspace_id=workspace_id,
            created_by=user_id,
            knowledge_base_id=knowledge_base_id,
            product_id=product.id,
            subject=data.subject,
            description=data.description,
            evidence_ids=[str(parent_id) for parent_id in parent_ids],  # JSONB 保存字符串数组
            expires_at=datetime.now(UTC) + timedelta(minutes=DRAFT_TTL_MINUTES),
        )

        session.add(record)  # 将草稿加入当前会话
        session.flush()  # 执行写入，取得自动生成的编号和默认版本；此时尚未提交
        result = TicketDraftSaved(
            id=record.id,
            version=record.version,
            expires_at=record.expires_at,
            product_name=product.name,
            product_sku=product.sku,
        )

    # 正常退出 with 后事务已提交；发生异常则回滚。
    return result
