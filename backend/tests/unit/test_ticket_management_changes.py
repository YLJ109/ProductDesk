"""工单实际差异、完整更新响应及分页契约的离线回归。"""

from contextlib import nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI

from app.modules.tickets.api.management import router
from app.modules.tickets.exceptions import TicketDraftConflictError
from app.modules.tickets.schemas import TicketUpdate
from app.modules.tickets.services import management


def fixture():
    """仅替换存储和权限边界，执行真实更新服务。"""
    now = datetime.now(UTC)
    record = SimpleNamespace(
        id=uuid4(),
        source_draft_id=uuid4(),
        workspace_id=uuid4(),
        knowledge_base_id=uuid4(),
        created_by=uuid4(),
        product_id=uuid4(),
        subject="原主题",
        status="open",
        description="问题",
        assigned_to=None,
        version=1,
        resolution_note=None,
        created_at=now,
        updated_at=now,
    )
    session = MagicMock()
    session.begin.return_value = nullcontext()
    session.scalar.return_value = record
    activity = SimpleNamespace(id=uuid4(), actor_id=record.created_by, status="open", note="历史记录", created_at=now)
    session.scalars.return_value.all.return_value = [activity]
    return record, session


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"status": "open"},
        {"subject": " 原主题 "},
        {"assigned_to": None},
        {"priority": "normal", "customer_reference": None, "due_at": None},
        {"status": "open", "subject": "原主题", "assigned_to": None, "note": "  "},
    ],
)
def test_no_actual_change_does_not_write(values):
    record, session = fixture()
    with (
        patch.object(management, "lock_active_workspace"),
        patch.object(management, "_query", return_value=(MagicMock(), SimpleNamespace(role="owner"))),
    ):
        with pytest.raises(TicketDraftConflictError, match="没有可提交"):
            management.update_ticket(
                session,
                TicketUpdate(version=1, **values),
                ticket_id=record.id,
                workspace_id=record.workspace_id,
                user_id=record.created_by,
            )
    assert record.version == 1
    session.add.assert_not_called()
    session.flush.assert_not_called()


@pytest.mark.parametrize(
    "values",
    [
        {"subject": "新主题"},
        {"note": "新说明"},
        {"status": "processing", "note": "正在排查"},
        {"priority": "urgent"},
        {"customer_reference": "C-123"},
        {"due_at": "2026-12-05T12:00:00+08:00"},
    ],
)
def test_update_returns_history_and_writes_once(values):
    record, session = fixture()
    with (
        patch.object(management, "lock_active_workspace"),
        patch.object(management, "_query", return_value=(MagicMock(), SimpleNamespace(role="owner"))),
    ):
        result = management.update_ticket(
            session,
            TicketUpdate(version=1, **values),
            ticket_id=record.id,
            workspace_id=record.workspace_id,
            user_id=record.created_by,
        )
    assert result.version == 2
    assert result.activities[0].note == "历史记录"
    session.add.assert_called_once()
    assert "负责人" not in session.add.call_args.args[0].note


def test_list_openapi_has_explicit_page_schema():
    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    response = schema["paths"]["/workspaces/{workspace_id}/tickets"]["get"]["responses"]["200"]
    assert response["content"]["application/json"]["schema"]["$ref"].endswith("/TicketPage")
    assert set(schema["components"]["schemas"]["TicketPage"]["required"]) == {"items", "total"}


def test_due_date_requires_timezone():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        TicketUpdate(version=1, due_at="2026-12-05T12:00:00")
