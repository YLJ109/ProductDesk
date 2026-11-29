"""上传接口验证：真实数据库和 Redis，文件写临时目录，测试数据回滚。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils import upload_validation
from app.common.utils.security import hash_password
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.integrations import storage
from app.integrations.exceptions import FileStorageError
from app.main import app
from app.modules.auth.models.user import User
from app.modules.auth.repositories.sessions import create_session, delete_session, get_session
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.products.models.product import Product
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    users = {role: uuid4() for role in ("owner", "member")}
    spaces, bases, products = ([uuid4(), uuid4()] for _ in range(3))
    tokens = {}
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with TemporaryDirectory(prefix="productdesk-upload-api-") as temp, engine.connect() as connection:
            root = Path(temp)
            upload_settings = SimpleNamespace(storage_root=root, max_upload_bytes=1000, max_pdf_pages=2)
            outer = connection.begin()

            def db():
                return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

            def isolated_db():
                with db() as session:
                    yield session

            try:
                with db() as session, session.begin():
                    password_hash = hash_password("Upload-test-2026!")
                    session.add_all(
                        [
                            User(
                                id=uid,
                                email=f"upload-api-{uid.hex}@example.com",
                                password_hash=password_hash,
                                status="active",
                            )
                            for uid in users.values()
                        ]
                    )
                    session.flush()
                    session.add_all(
                        [
                            Workspace(id=wid, name="上传接口测试", owner_id=users["owner"], status="active")
                            for wid in spaces
                        ]
                    )
                    session.flush()
                    for role, uid in users.items():
                        session.add(Membership(workspace_id=spaces[0], user_id=uid, role=role, status="active"))
                    session.add(
                        Membership(workspace_id=spaces[1], user_id=users["owner"], role="owner", status="active")
                    )
                    for i in range(2):
                        session.add(
                            KnowledgeBase(id=bases[i], workspace_id=spaces[i], name="资料", visibility="managers")
                        )
                        session.add(
                            Product(
                                id=products[i], workspace_id=spaces[i], sku=f"upload-api-{uuid4().hex}", name="产品"
                            )
                        )

                app.dependency_overrides[get_db] = isolated_db
                for role, uid in users.items():
                    tokens[role] = create_session(redis_client, uid, 1, ttl_seconds=300)

                with (
                    patch.object(storage, "get_settings", return_value=upload_settings),
                    patch.object(upload_validation, "get_settings", return_value=upload_settings),
                    patch("app.modules.knowledge.services.document.enqueue_parse_job"),  # 不向真实队列发送测试任务
                    TestClient(app) as client,
                ):
                    url = f"/api/v1/workspaces/{spaces[0]}/knowledge-bases/{bases[0]}/documents"

                    def login(role=None):
                        client.cookies.clear()
                        client.headers.pop("X-CSRF-Token", None)
                        client.headers["Origin"] = settings.trusted_origins[0]
                        if role:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                            stored = get_session(redis_client, tokens[role])
                            assert stored is not None
                            client.headers["X-CSRF-Token"] = stored.csrf_token

                    def send(path=url, content=b"document text", filename="manual.txt", data=None):
                        return client.post(
                            path, files={"file": (filename, content, "application/octet-stream")}, data=data
                        )

                    login()
                    check(send().status_code == 401, "未登录不能上传")
                    login("owner")
                    client.headers.pop("X-CSRF-Token")
                    check(send().status_code == 403, "缺少 CSRF 被拒绝")
                    client.headers["X-CSRF-Token"] = "x" * 43
                    check(send().status_code == 403, "错误 CSRF 被拒绝")
                    login("owner")
                    client.headers["Origin"] = "https://untrusted.example"
                    check(send().status_code == 403, "不可信来源被拒绝")

                    login("owner")
                    response = send(data={"product_id": str(products[0])})
                    check(response.status_code == 201, f"文件表单上传成功（实际 {response.status_code}）")
                    body = response.json()
                    check(
                        body["document"]["product_id"] == str(products[0])
                        and body["document"]["knowledge_base_id"] == str(bases[0]),
                        "表单产品编号和路径知识库正确传入",
                    )
                    check(
                        body["version"]["status"] == "uploaded" and body["document"]["active_version_id"] is None,
                        "返回待处理版本，尚未发布",
                    )
                    check(
                        "object_key" not in body["version"] and "content_hash" not in body["document"],
                        "响应不泄露内部存储信息",
                    )
                    check(
                        body["job"]["document_version_id"] == body["version"]["id"]
                        and body["job"]["workspace_id"] == str(spaces[0]),
                        "上传响应包含关联本次版本的任务",
                    )
                    check(body["job"]["status"] == "queued" and body["job"]["progress"] == 0, "新任务处于排队状态")
                    client.headers.pop("X-CSRF-Token", None)
                    task = client.get(f"/api/v1/workspaces/{spaces[0]}/jobs/{body['job']['id']}")
                    check(
                        task.status_code == 200 and task.json() == body["job"],
                        "上传返回的任务编号可直接查询，GET 无需 CSRF",
                    )
                    login("owner")
                    response = send(filename="guide.md")
                    check(
                        response.status_code == 201 and response.json()["document"]["product_id"] is None,
                        "不传产品编号也能上传",
                    )

                    login("member")
                    check(send().status_code == 403, "普通成员不能上传")
                    login("owner")
                    wrong_base = f"/api/v1/workspaces/{spaces[0]}/knowledge-bases/{bases[1]}/documents"
                    response = send(path=wrong_base)
                    check(
                        response.status_code == 404 and response.json() == {"detail": "知识库不存在或不可访问"},
                        "跨空间知识库映射为 404",
                    )
                    check(send(data={"product_id": str(products[1])}).status_code == 404, "跨空间产品被拒绝")
                    check(send(data={"product_id": "invalid"}).status_code == 422, "非法产品编号被拒绝")
                    check(
                        client.post(url, data={"product_id": str(products[0])}).status_code == 422, "缺少文件字段被拒绝"
                    )
                    for filename, content in (("bad.exe", b"x"), ("empty.txt", b""), ("fake.pdf", b"not pdf")):
                        response = send(filename=filename, content=content)
                        check(
                            response.status_code == 400 and isinstance(response.json()["detail"], str),
                            "上传格式异常映射为 400",
                        )
                        check(response.headers.get("Cache-Control") == "no-store", "上传异常禁止缓存")
                    check(send(content=b"x" * 1001).status_code == 413, "实际文件超限映射为 413")
                    with patch.object(storage, "save_upload", side_effect=FileStorageError("internal-path-test")):
                        response = send()
                        check(
                            response.status_code == 503 and "internal-path-test" not in response.text,
                            "存储失败映射为 503，不泄露内部错误",
                        )
                    with db() as session:
                        docs = session.scalar(
                            select(func.count()).select_from(Document).where(Document.workspace_id.in_(spaces))
                        )
                        versions = session.scalar(
                            select(func.count())
                            .select_from(DocumentVersion)
                            .join(Document, DocumentVersion.document_id == Document.id)
                            .where(Document.workspace_id.in_(spaces))
                        )
                        jobs = session.scalar(select(func.count()).select_from(Job).where(Job.workspace_id.in_(spaces)))
                        check(docs == versions == jobs == 2, "只有两次成功上传留下文档、版本和任务")
                    check(len([p for p in root.rglob("*") if p.is_file()]) == 2, "失败请求没有留下多余原文件")
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens.values():
            delete_session(redis_client, token)

    with Session(engine) as session:
        for model, column, ids in (
            (Job, Job.workspace_id, spaces),
            (Document, Document.workspace_id, spaces),
            (KnowledgeBase, KnowledgeBase.id, bases),
            (Product, Product.id, products),
            (Membership, Membership.workspace_id, spaces),
            (Workspace, Workspace.id, spaces),
            (User, User.id, list(users.values())),
        ):
            check(
                session.scalar(select(func.count()).select_from(model).where(column.in_(ids))) == 0,
                f"{model.__tablename__} 测试数据已回滚",
            )
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话已清理")
    check(not root.exists(), "临时上传目录已清理")
    print(f"文档上传 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
