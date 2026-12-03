"""工单新增字段真实数据库回读、版本冲突及无变化保护。"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.products.models.product import Product
from app.modules.tickets.exceptions import TicketDraftConflictError
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_activity import TicketActivity
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketUpdate
from app.modules.tickets.services.management import read_ticket, update_ticket
from tests.integration.test_business_audit import isolated as isolated

pytestmark = pytest.mark.integration


def test_fields_round_trip_and_conflict(isolated):
    engine, scope = isolated
    base_id, product_id, draft_id, ticket_id = [uuid4() for _ in range(4)]
    with Session(engine) as session, session.begin():
        session.add(
            KnowledgeBase(id=base_id, workspace_id=scope["workspace_id"], name="fixture", visibility="workspace")
        )
        session.add(Product(id=product_id, workspace_id=scope["workspace_id"], sku="fixture", name="fixture"))
        session.flush()
        common = dict(
            workspace_id=scope["workspace_id"],
            knowledge_base_id=base_id,
            created_by=scope["user_id"],
            product_id=product_id,
            subject="fixture",
            description="fixture",
        )
        session.add(TicketDraft(id=draft_id, expires_at=datetime.now(UTC) + timedelta(hours=1), **common))
        session.flush()
        session.add(Ticket(id=ticket_id, source_draft_id=draft_id, **common))
    due = datetime(2026, 12, 5, 12, tzinfo=UTC)
    with Session(engine) as session:
        result = update_ticket(
            session,
            TicketUpdate(version=1, customer_reference="C-123", priority="urgent", due_at=due),
            ticket_id=ticket_id,
            **scope,
        )
        assert result.version == 2 and result.customer_reference == "C-123" and result.due_at == due
    with Session(engine) as session:
        with pytest.raises(TicketDraftConflictError):
            update_ticket(session, TicketUpdate(version=1, priority="low"), ticket_id=ticket_id, **scope)
    with Session(engine) as session:
        with pytest.raises(TicketDraftConflictError, match="没有可提交"):
            update_ticket(
                session,
                TicketUpdate(version=2, customer_reference="C-123", priority="urgent", due_at=due),
                ticket_id=ticket_id,
                **scope,
            )
    with Session(engine) as session:
        result = read_ticket(session, ticket_id=ticket_id, **scope)
        assert result.priority == "urgent" and result.version == 2
        assert len(list(session.scalars(select(TicketActivity)))) == 1
