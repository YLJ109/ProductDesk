"""预览数据库集成：真实 PostgreSQL、临时产物；身份依赖替换，不访问 Redis 或 MinerU。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.web.dependencies import require_current_user
from app.db.session import engine, get_db
from app.integrations import storage
from app.main import app
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    spaces = [uuid4(), uuid4()]
    names = ("shared", "private", "other", "deleted", "waiting", "broken")
    documents = {name: uuid4() for name in names}
    versions = {name: uuid4() for name in names}
    bases = {name: uuid4() for name in ("shared", "private", "other")}
    older = uuid4()
    previous = app.dependency_overrides.copy()
    identity = {"role": "owner"}

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def current_user():
        if identity["role"] is None:
            raise LoginRequiredError("请先登录")
        return SimpleNamespace(id=users[identity["role"]])

    with TemporaryDirectory(prefix="productdesk-preview-db-") as temp, engine.connect() as connection:
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def isolated_db():
            with db() as session:
                yield session

        try:
            now = datetime.now(UTC)
            with db() as session, session.begin():
                session.add_all(
                    [User(id=uid, email=f"preview-{uid.hex}@example.com", status="active") for uid in users.values()]
                )
                session.flush()
                session.add_all(
                    [Workspace(id=wid, name="预览集成测试", owner_id=users["owner"], status="active") for wid in spaces]
                )
                session.flush()
                for role in ("owner", "admin", "member", "removed"):
                    session.add(
                        Membership(
                            workspace_id=spaces[0],
                            user_id=users[role],
                            role="member" if role == "removed" else role,
                            status="removed" if role == "removed" else "active",
                        )
                    )
                for name, bid in bases.items():
                    session.add(
                        KnowledgeBase(
                            id=bid,
                            workspace_id=spaces[1] if name == "other" else spaces[0],
                            name=name,
                            visibility="managers" if name == "private" else "workspace",
                        )
                    )
                session.flush()
                for name, did in documents.items():
                    base = name if name in ("private", "other") else "shared"
                    session.add(
                        Document(
                            id=did,
                            workspace_id=spaces[1] if name == "other" else spaces[0],
                            knowledge_base_id=bases[base],
                            filename=f"{name}.pdf",
                            size_bytes=10,
                            content_hash="a" * 64,
                            deleted_at=now if name == "deleted" else None,
                        )
                    )
                session.flush()
                for name, vid in versions.items():
                    key = None if name == "waiting" else f"parsed/{vid.hex}/{uuid4().hex}.json"
                    if key:
                        target = Path(temp) / key
                        target.parent.mkdir(parents=True)
                        target.write_bytes(
                            b"invalid-json"
                            if name == "broken"
                            else b'{"parser_version":"test-v1","blocks":[{"text":"preview content"}]}'
                        )
                    session.add(
                        DocumentVersion(
                            id=vid,
                            document_id=documents[name],
                            object_key=f"documents/{uuid4().hex}/source",
                            status="uploaded" if name == "waiting" else "parsing",
                            parsed_object_key=key,
                            parser_version=None if name == "waiting" else "test-v1",
                            created_at=now,
                        )
                    )
                session.add(
                    DocumentVersion(
                        id=older,
                        document_id=documents["shared"],
                        object_key=f"documents/{uuid4().hex}/source",
                        status="uploaded",
                        created_at=now - timedelta(days=1),
                    )
                )

            app.dependency_overrides[get_db] = isolated_db
            app.dependency_overrides[require_current_user] = current_user
            with (
                patch.object(
                    storage,
                    "get_settings",
                    return_value=SimpleNamespace(storage_root=Path(temp), max_parsed_bytes=1024),
                ),
                TestClient(app) as client,
            ):

                def fetch(name="shared", role="owner", listing=False, version=None, base=None):
                    identity["role"] = role
                    prefix = f"/api/v1/workspaces/{spaces[0]}/knowledge-bases/{bases[base or (name if name in ('private', 'other') else 'shared')]}/documents/{documents[name]}/versions"
                    return client.get(prefix if listing else f"{prefix}/{version or versions[name]}/preview")

                for listing in (False, True):
                    check(fetch(role=None, listing=listing).status_code == 401, "预览和版本列表要求登录")
                    for role in ("owner", "admin", "member"):
                        response = fetch(role=role, listing=listing)
                        check(
                            response.status_code == 200 and response.headers["cache-control"] == "no-store",
                            f"{role} 可读取共享文档，GET 无需 CSRF",
                        )
                    for role in ("removed", "outsider"):
                        check(fetch(role=role, listing=listing).status_code == 404, f"{role} 无法访问")
                    check(
                        fetch("private", role="member", listing=listing).status_code == 404,
                        "普通成员不能读取内部知识库",
                    )
                    for role in ("owner", "admin"):
                        check(
                            fetch("private", role=role, listing=listing).status_code == 200, f"{role} 可读取内部知识库"
                        )
                    for name in ("other", "deleted"):
                        check(fetch(name, listing=listing).status_code == 404, "跨空间和已删除文档被拒绝")
                    check(fetch(base="private", listing=listing).status_code == 404, "替换知识库编号无法读取共享文档")

                listing = fetch(listing=True).json()
                check([item["id"] for item in listing] == [str(versions["shared"]), str(older)], "版本按时间倒序返回")
                check(
                    "object_key" not in listing[0] and "parsed_object_key" not in listing[0], "版本列表不返回文件位置"
                )
                check(fetch(version=versions["private"]).status_code == 404, "同空间替换版本编号也无法读取其他文档")
                check(fetch("waiting").status_code == 409, "尚无产物返回 409")
                check(fetch("broken").status_code == 503, "损坏解析产物返回存储错误")
                check(
                    fetch().json()["content"]["blocks"][0]["text"] == "preview content",
                    "真实数据库关联临时产物读取成功",
                )
                with db() as session, session.begin():
                    session.get(Workspace, spaces[0]).status = "archived"
                check(
                    fetch().status_code == fetch(listing=True).status_code == 404,
                    "空间归档后预览和版本列表立即不可访问",
                )
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous)
            outer.rollback()

        with connection.begin():
            check(
                connection.scalar(select(func.count()).select_from(User).where(User.id.in_(users.values()))) == 0,
                "测试记录回滚",
            )
    print(f"预览数据库验证通过：{checked} 项，临时文件已清理")


if __name__ == "__main__":
    main()
