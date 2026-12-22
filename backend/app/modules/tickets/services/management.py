"""空间内售后单查询和最小处理流程。"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.common.query import text_filter
from app.modules.auth.models.user import User
from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_activity import TicketActivity
from app.modules.tickets.schemas import TicketActivityPage, TicketActivityRead, TicketDetail, TicketUpdate
from app.modules.workspaces.exceptions import WorkspacePermissionError
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.services.workspace import lock_active_workspace, require_workspace_member


def _query(session: Session, *, workspace_id: UUID, user_id: UUID):
    """管理员查看空间工单，成员仅查看本人创建或分配给自己的工单。"""
    member = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
    query = select(Ticket).where(Ticket.workspace_id == workspace_id, Ticket.deleted_at.is_(None))
    if member.role not in ("owner", "admin"):
        query = query.where((Ticket.created_by == user_id) | (Ticket.assigned_to == user_id))
    return query, member


def list_tickets(
    session: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    q: str = "",
):
    """按权限、状态分页，统计和列表使用相同过滤。"""
    query, _ = _query(session, workspace_id=workspace_id, user_id=user_id)
    query = query.where(text_filter(q, Ticket.subject, Ticket.description))
    if status:
        query = query.where(Ticket.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.scalars(
        query.order_by(Ticket.created_at.desc(), Ticket.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    labels = identity_labels(session, workspace_id, [row.assigned_to for row in rows])
    items = [TicketDetail.model_validate(row) for row in rows]
    for item in items:
        item.assignee_label = labels.get(item.assigned_to, "未分配")
    return {"items": items, "total": total}


def identity_labels(session: Session, workspace_id: UUID, ids: list[UUID | None]) -> dict:
    """仅解析已授权工单涉及的人员；退出、停用或缺失时不暴露邮箱。"""
    wanted = {value for value in ids if value is not None}
    if not wanted:
        return {}
    rows = session.execute(
        select(User.id, User.email, User.status, Membership.status)
        .outerjoin(Membership, (Membership.user_id == User.id) & (Membership.workspace_id == workspace_id))
        .where(User.id.in_(wanted))
    ).all()
    labels = {value: "人员不可用" for value in wanted}
    for uid, email, status, membership in rows:
        labels[uid] = (
            email
            if status == "active" and membership == "active"
            else ("已停用人员" if status != "active" else "已退出空间人员")
        )
    return labels


def _activity_page(
    session: Session, *, ticket_id: UUID, workspace_id: UUID, cursor: str | None = None, limit: int = 20
) -> TicketActivityPage:
    """按时间和编号倒序读取有界窗口；新于游标的记录需刷新，不承诺事务快照。"""
    query = select(TicketActivity).where(TicketActivity.ticket_id == ticket_id)
    if cursor is not None:
        try:
            timestamp, identifier = cursor.rsplit("|", 1)
            created_at = datetime.fromisoformat(timestamp)
            if created_at.tzinfo is None:
                raise ValueError("timezone required")
            identifier = UUID(identifier)
        except (ValueError, TypeError) as error:
            raise TicketDraftConflictError("活动游标无效，请刷新详情") from error
        query = query.where(tuple_(TicketActivity.created_at, TicketActivity.id) < (created_at, identifier))
    rows = session.scalars(
        query.order_by(TicketActivity.created_at.desc(), TicketActivity.id.desc()).limit(limit + 1)
    ).all()
    visible = rows[:limit]
    labels = identity_labels(session, workspace_id, [row.actor_id for row in visible])
    items = [TicketActivityRead.model_validate(row) for row in visible]
    for item in items:
        item.actor_label = labels.get(item.actor_id, "人员不可用")
    next_cursor = None
    if len(rows) > limit:
        last = visible[-1]
        timestamp = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=UTC)
        next_cursor = f"{timestamp.isoformat()}|{last.id}"
    return TicketActivityPage(items=items, next_cursor=next_cursor)


def list_activities(
    session: Session, *, ticket_id: UUID, workspace_id: UUID, user_id: UUID, cursor: str | None = None, limit: int = 20
) -> TicketActivityPage:
    """每次加载都重新校验空间及工单权限。"""
    query, _ = _query(session, workspace_id=workspace_id, user_id=user_id)
    if session.scalar(query.where(Ticket.id == ticket_id)) is None:
        raise TicketDraftNotFoundError("售后单不存在或不可访问")
    return _activity_page(session, ticket_id=ticket_id, workspace_id=workspace_id, cursor=cursor, limit=limit)


def read_ticket(session: Session, *, ticket_id: UUID, workspace_id: UUID, user_id: UUID) -> TicketDetail:
    """已删除聊天或知识库不抹去正式业务记录，但空间成员权限仍须有效。"""
    query, _ = _query(session, workspace_id=workspace_id, user_id=user_id)
    record = session.scalar(query.where(Ticket.id == ticket_id))
    if record is None:
        raise TicketDraftNotFoundError("售后单不存在或不可访问")
    result = TicketDetail.model_validate(record)
    result.assignee_label = identity_labels(session, workspace_id, [record.assigned_to]).get(
        record.assigned_to, "未分配"
    )
    page = _activity_page(session, ticket_id=ticket_id, workspace_id=workspace_id)
    result.activities = page.items
    result.activities_next_cursor = page.next_cursor
    return result


def update_ticket(
    session: Session, data: TicketUpdate, *, ticket_id: UUID, workspace_id: UUID, user_id: UUID
) -> TicketDetail:
    """锁定工单、校验版本后追加记录，与状态修改原子提交。"""
    with session.begin():
        lock_active_workspace(session, workspace_id=workspace_id)
        query, member = _query(session, workspace_id=workspace_id, user_id=user_id)
        record = session.scalar(query.where(Ticket.id == ticket_id).with_for_update())
        if record is None:
            raise TicketDraftNotFoundError("售后单不存在或不可访问")
        manager = member.role in ("owner", "admin")
        if not manager and record.assigned_to != user_id:
            raise WorkspacePermissionError("仅管理员或当前负责人可以处理工单")
        if record.version != data.version:
            raise TicketDraftConflictError("工单已被修改，请刷新后重试")
        metadata_changed = False
        for field in ("customer_reference", "priority", "due_at"):
            if field in data.model_fields_set:
                value = getattr(data, field)
                if field == "priority" and value is None:
                    raise TicketDraftConflictError("优先级不能为空")
                previous = getattr(record, field, "normal" if field == "priority" else None)
                if previous != value:
                    metadata_changed = True
                    setattr(record, field, value)
        previous_subject = record.subject
        previous_status = record.status
        previous_assignee = record.assigned_to
        if data.subject is not None:
            record.subject = data.subject
        if "assigned_to" in data.model_fields_set:
            if not manager:
                raise WorkspacePermissionError("只有管理员可以分配负责人")
            if data.assigned_to:
                target = session.scalar(
                    select(Membership)
                    .join(User, User.id == Membership.user_id)
                    .where(
                        Membership.workspace_id == workspace_id,
                        Membership.user_id == data.assigned_to,
                        Membership.status == "active",
                        User.status == "active",
                    )
                )
                if target is None:
                    raise TicketDraftConflictError("负责人必须是有效空间成员")
            record.assigned_to = data.assigned_to
        if data.status is not None and data.status != record.status:
            allowed = {"open": {"processing", "closed"}, "processing": {"closed"}, "closed": {"processing"}}
            if data.status not in allowed[record.status]:
                raise TicketDraftConflictError("不允许该状态转换")
            if not data.note:
                raise TicketDraftConflictError("变更状态时须填写处理说明")
            record.status = data.status
        if (
            (record.subject, record.status, record.assigned_to)
            == (previous_subject, previous_status, previous_assignee)
            and not data.note
            and not metadata_changed
        ):
            raise TicketDraftConflictError("没有可提交的修改")
        if data.note:
            record.resolution_note = data.note
        now = datetime.now(UTC)
        record.version += 1
        record.updated_at = now
        assignment = f"标题：{previous_subject} → {record.subject}。" if previous_subject != record.subject else ""
        assignment += "更新客户编号、优先级或到期时间。" if metadata_changed else ""
        assignment += f"负责人：{record.assigned_to or '未分配'}。" if previous_assignee != record.assigned_to else ""
        session.add(
            TicketActivity(
                ticket_id=record.id,
                actor_id=user_id,
                status=record.status,
                note=assignment + (data.note or ("" if assignment else "更新工单")),
            )
        )
        session.flush()
        result = read_ticket(session, ticket_id=ticket_id, workspace_id=workspace_id, user_id=user_id)
    return result


def delete_ticket(session: Session, *, workspace_id: UUID, user_id: UUID, ticket_id: UUID, version: int) -> None:
    """仅管理员可软删除；保留草稿幂等关系和操作轨迹。"""
    with session.begin():
        lock_active_workspace(session, workspace_id=workspace_id)
        query, member = _query(session, workspace_id=workspace_id, user_id=user_id)
        if member.role not in ("owner", "admin"):
            raise WorkspacePermissionError("只有管理员可以删除工单")
        record = session.scalar(query.where(Ticket.id == ticket_id).with_for_update())
        if record is None:
            raise TicketDraftNotFoundError("售后单不存在或已删除")
        if record.version != version:
            raise TicketDraftConflictError("工单已变化，请刷新后重试")
        record.deleted_at = datetime.now(UTC)
        record.version += 1
        session.add(
            TicketActivity(ticket_id=record.id, actor_id=user_id, status=record.status, note="删除工单（保留审计记录）")
        )
