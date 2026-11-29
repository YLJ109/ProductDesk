"""空间创建与失败回滚验证；外层事务清理测试数据，不验证独立连接提交。"""

from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import engine
from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.models.user import User
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.repositories import workspace as workspace_repository
from app.modules.workspaces.schemas.workspace import WorkspaceCreate
from app.modules.workspaces.services.workspace import create_workspace


def main() -> None:
    user_id = uuid4()
    email = f"workspace-test-{user_id.hex}@example.com"
    failed_name = f"failed-{uuid4().hex}"
    workspace_id = None

    with engine.connect() as connection:
        # Service 的事务使用保存点，外层事务负责最终清理。
        outer = connection.begin()

        try:
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                with session.begin():
                    session.add(User(id=user_id, email=email, status="active"))

            with Session(connection, join_transaction_mode="create_savepoint") as session:
                result = create_workspace(session, WorkspaceCreate(name="测试空间"), owner_id=user_id)
                workspace_id = result.id

                assert result.name == "测试空间"
                assert result.owner_id == user_id
                assert result.status == "active"

                membership = session.get(Membership, (workspace_id, user_id))
                assert membership is not None
                assert membership.role == "owner"
                assert membership.status == "active"

            print("PASS 1: 创建空间时同时建立所有者成员")

            with Session(connection, join_transaction_mode="create_savepoint") as session:
                # 空间已插入后，模拟成员写入失败，检查两步操作的原子性。
                with patch.object(
                    workspace_repository, "create_owner_membership", side_effect=RuntimeError("模拟成员写入失败")
                ):
                    try:
                        create_workspace(session, WorkspaceCreate(name=failed_name), owner_id=user_id)
                    except RuntimeError as exc:
                        assert str(exc) == "模拟成员写入失败"
                    else:
                        raise AssertionError("预期出现异常，但创建操作成功了")

                statement = select(func.count()).select_from(Workspace).where(Workspace.name == failed_name)
                assert session.scalar(statement) == 0

            print("PASS 2: 成员写入失败时，空间记录一起回滚")

            with Session(connection, join_transaction_mode="create_savepoint") as session:
                try:
                    create_workspace(session, WorkspaceCreate(name="不应创建"), owner_id=uuid4())
                except AccountUnavailableError:
                    pass
                else:
                    raise AssertionError("不存在的用户不应该创建空间")

            print("PASS 3: 不存在的用户被拒绝")

        finally:
            # 断言失败或发生其他异常时，也清理本轮事务。
            outer.rollback()

    with Session(engine) as session:
        assert session.get(User, user_id) is None
        if workspace_id is not None:
            assert session.get(Workspace, workspace_id) is None
            assert session.get(Membership, (workspace_id, user_id)) is None

    print("PASS 4: 测试账号、空间和成员数据已回滚")
    print("工作空间 Service 验证通过")


if __name__ == "__main__":
    main()
