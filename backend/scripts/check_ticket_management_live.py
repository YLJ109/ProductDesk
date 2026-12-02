"""真实数据库工单权限、修改与软删除回滚验证。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.schemas import TicketUpdate
from app.modules.tickets.services.management import delete_ticket, read_ticket, update_ticket
from app.modules.workspaces.exceptions import WorkspacePermissionError
from app.modules.workspaces.models.workspace import Workspace


def main():
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as s:
                with s.begin():
                    user = s.scalar(select(User).where(User.email == "3154524845@qq.com"))
                    workspace = s.scalar(
                        select(Workspace).where(
                            Workspace.owner_id == user.id,
                            Workspace.name == "文件协作服务",
                            Workspace.deleted_at.is_(None),
                        )
                    )
                    scope = dict(workspace_id=workspace.id, user_id=user.id)
                with s.begin():
                    ticket = s.scalar(
                        select(Ticket).where(Ticket.workspace_id == scope["workspace_id"], Ticket.deleted_at.is_(None))
                    )
                    tid, version, member_id = ticket.id, ticket.version, ticket.assigned_to
                try:
                    delete_ticket(
                        s, ticket_id=tid, workspace_id=scope["workspace_id"], user_id=member_id, version=version
                    )
                    raise AssertionError("普通负责人不能删除工单")
                except WorkspacePermissionError:
                    pass
                changed = update_ticket(
                    s,
                    TicketUpdate(version=version, subject="回滚测试标题"),
                    ticket_id=tid,
                    workspace_id=scope["workspace_id"],
                    user_id=scope["user_id"],
                )
                assert changed.subject == "回滚测试标题" and changed.version == version + 1
                try:
                    delete_ticket(
                        s, ticket_id=tid, workspace_id=scope["workspace_id"], user_id=scope["user_id"], version=version
                    )
                    raise AssertionError("旧版本删除被接受")
                except TicketDraftConflictError:
                    pass
                delete_ticket(
                    s,
                    ticket_id=tid,
                    workspace_id=scope["workspace_id"],
                    user_id=scope["user_id"],
                    version=changed.version,
                )
                try:
                    read_ticket(s, ticket_id=tid, workspace_id=scope["workspace_id"], user_id=scope["user_id"])
                    raise AssertionError("已删除工单仍可读取")
                except TicketDraftNotFoundError:
                    pass
                print("通过：真实数据库工单改名、并发版本拒绝、删除后不可读；全部变更回滚")
        finally:
            transaction.rollback()


if __name__ == "__main__":
    main()
