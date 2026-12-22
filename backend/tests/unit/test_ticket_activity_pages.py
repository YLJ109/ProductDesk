"""真实 SQL 游标窗口与最小身份字段的离线回归。"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.tickets.models.ticket_activity import TicketActivity
from app.modules.tickets.services import management


def test_stable_cursor_same_timestamp_and_concurrent_insert():
    engine = create_engine("sqlite://")
    TicketActivity.__table__.create(engine)
    ticket_id, actor_id, workspace_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    with Session(engine) as session, patch.object(management, "identity_labels", return_value={}):
        for number in range(1, 46):
            session.add(
                TicketActivity(
                    id=UUID(int=number),
                    ticket_id=ticket_id,
                    actor_id=actor_id,
                    status="open",
                    note=str(number),
                    created_at=now,
                )
            )
        session.flush()
        first = management._activity_page(session, ticket_id=ticket_id, workspace_id=workspace_id)
        assert [item.id.int for item in first.items] == list(range(45, 25, -1))
        session.add(
            TicketActivity(
                id=UUID(int=99),
                ticket_id=ticket_id,
                actor_id=actor_id,
                status="open",
                note="new",
                created_at=now + timedelta(seconds=1),
            )
        )
        session.add(
            TicketActivity(
                id=UUID(int=98),
                ticket_id=ticket_id,
                actor_id=actor_id,
                status="open",
                note="same timestamp new",
                created_at=now,
            )
        )
        session.flush()
        second = management._activity_page(
            session, ticket_id=ticket_id, workspace_id=workspace_id, cursor=first.next_cursor
        )
        third = management._activity_page(
            session, ticket_id=ticket_id, workspace_id=workspace_id, cursor=second.next_cursor
        )
        assert [item.id.int for item in first.items + second.items + third.items] == list(range(45, 0, -1))
        assert third.next_cursor is None
        refreshed = management._activity_page(session, ticket_id=ticket_id, workspace_id=workspace_id)
        assert refreshed.items[0].id.int == 99
    engine.dispose()


@pytest.mark.parametrize("cursor", ["", "bad", "2026-12-03T00:00:00|bad", "2026-12-03T00:00:00|" + str(uuid4())])
def test_invalid_cursor_rejected(cursor):
    with pytest.raises(TicketDraftConflictError):
        management._activity_page(MagicMock(), ticket_id=uuid4(), workspace_id=uuid4(), cursor=cursor)


def test_activity_permission_checked_before_read():
    session = MagicMock()
    session.scalar.return_value = None
    with patch.object(management, "_query", return_value=(MagicMock(), None)):
        with pytest.raises(TicketDraftNotFoundError):
            management.list_activities(session, ticket_id=uuid4(), workspace_id=uuid4(), user_id=uuid4())
    session.scalars.assert_not_called()


def test_identity_minimal_active_departed_disabled_missing():
    ids = [uuid4() for _ in range(4)]
    session = MagicMock()
    session.execute.return_value.all.return_value = [
        (ids[0], "active@example.com", "active", "active"),
        (ids[1], "hidden@example.com", "active", None),
        (ids[2], "hidden@example.com", "disabled", "active"),
    ]
    labels = management.identity_labels(session, uuid4(), ids)
    assert labels[ids[0]] == "active@example.com"
    assert labels[ids[1]] == "已退出空间人员"
    assert labels[ids[2]] == "已停用人员"
    assert labels[ids[3]] == "人员不可用"
    assert "hidden@example.com" not in labels.values()


def test_cursor_preserves_timezone_offset():
    timestamp = datetime.fromisoformat("2026-12-03T08:00:00+08:00")
    session = MagicMock()
    rows = [
        SimpleNamespace(id=uuid4(), actor_id=uuid4(), status="open", note="note", created_at=timestamp)
        for _ in range(2)
    ]
    session.scalars.return_value.all.return_value = rows
    with patch.object(management, "identity_labels", return_value={}):
        page = management._activity_page(session, ticket_id=uuid4(), workspace_id=uuid4(), limit=1)
    assert datetime.fromisoformat(page.next_cursor.rsplit("|", 1)[0]) == timestamp
