"""受授权的本地企业支持演示数据：真实文档、标明演示的人员与工单。"""

import argparse
import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import select

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.services.document import upload_document
from app.modules.products.models.product import Product
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_activity import TicketActivity
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.services.workspace import manage_workspace

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "enterprise-support"
OWNER_EMAIL = "3154524845@qq.com"
OLD_IDS = [UUID("c94e6a97-9ada-4d9c-bf11-d5f42b9df5e3"), UUID("3a8f271b-b623-40b0-a77b-3621699c4d55")]


def seed(root: Path = ROOT):
    """幂等准备结构，文档走生产上传/解析/索引链路。"""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    scenarios = json.loads((root / "scenarios.json").read_text(encoding="utf-8"))
    now = datetime.now(UTC)
    with SessionLocal.begin() as session:
        owner = session.scalar(select(User).where(User.email == OWNER_EMAIL, User.status == "active"))
        if not owner:
            raise RuntimeError("目标账号不存在")
        owner_id = owner.id
        members = []
        for name in ("demo-support", "demo-engineer", "demo-knowledge-admin"):
            email = name + "@example.com"
            account = session.scalar(select(User).where(User.email == email))
            if account is None:
                account = User(email=email, status="active", password_hash=None)
                session.add(account)
                session.flush()
            members.append(account.id)
        scopes = {}
        for row in manifest:
            space_name, product_name, base_name = row["workspace"], row["product"], row["knowledge_base"]
            workspace = session.scalar(
                select(Workspace).where(
                    Workspace.owner_id == owner_id, Workspace.name == space_name, Workspace.deleted_at.is_(None)
                )
            )
            if workspace is None:
                workspace = Workspace(owner_id=owner_id, name=space_name)
                session.add(workspace)
                session.flush()
                session.add(Membership(workspace_id=workspace.id, user_id=owner_id, role="owner", status="active"))
                for index, member_id in enumerate(members):
                    session.add(
                        Membership(
                            workspace_id=workspace.id,
                            user_id=member_id,
                            role="admin" if index == 2 else "member",
                            status="active",
                        )
                    )
                for index in range(2):
                    session.add(
                        Invitation(
                            workspace_id=workspace.id,
                            email=f"demo-invite-{index + 1}@example.com",
                            role="member",
                            token_digest=sha256(token_urlsafe(32).encode()).hexdigest(),
                            invited_by=owner_id,
                            expires_at=now + timedelta(days=7),
                        )
                    )
            product = session.scalar(
                select(Product).where(Product.workspace_id == workspace.id, Product.sku == product_name.upper())
            )
            if product is None:
                product = Product(
                    workspace_id=workspace.id,
                    sku=product_name.upper(),
                    name=product_name,
                    description=row.get("product_description")
                    or f"{product_name} 开源产品支持场景。知识库为官方手册快照；成员、邀请与工单为演示数据，不代表官方商业支持或承诺。",
                )
                session.add(product)
                session.flush()
            base = session.scalar(
                select(KnowledgeBase).where(
                    KnowledgeBase.workspace_id == workspace.id,
                    KnowledgeBase.name == base_name,
                    KnowledgeBase.deleted_at.is_(None),
                )
            )
            if base is None:
                base = KnowledgeBase(workspace_id=workspace.id, name=base_name, visibility="workspace")
                session.add(base)
                session.flush()
                case = scenarios[f"{product_name}|{base_name}"]
                title = f"【演示】{product_name} · {case['subject']}"
                draft = TicketDraft(
                    workspace_id=workspace.id,
                    knowledge_base_id=base.id,
                    product_id=product.id,
                    created_by=owner_id,
                    subject=title,
                    description=case["description"],
                    status="confirmed",
                    expires_at=now + timedelta(days=1),
                )
                session.add(draft)
                session.flush()
                ticket = Ticket(
                    source_draft_id=draft.id,
                    workspace_id=workspace.id,
                    knowledge_base_id=base.id,
                    product_id=product.id,
                    created_by=owner_id,
                    subject=title,
                    description=draft.description,
                    assigned_to=members[0],
                    status="open",
                )
                session.add(ticket)
                session.flush()
                session.add(
                    TicketActivity(
                        ticket_id=ticket.id,
                        actor_id=owner_id,
                        status="open",
                        note="授权创建的演示记录；未向外部客户发送通知。",
                    )
                )
            scopes[(space_name, base_name)] = (workspace.id, base.id, product.id)
    for row in manifest:
        workspace_id, base_id, product_id = scopes[(row["workspace"], row["knowledge_base"])]
        file = root / row["file"]
        content = file.read_bytes()
        if sha256(content).hexdigest() != row["sha256"]:
            raise RuntimeError(f"文档内容校验失败：{file}")
        with SessionLocal() as session:
            exists = session.scalar(
                select(Document).where(
                    Document.workspace_id == workspace_id,
                    Document.knowledge_base_id == base_id,
                    Document.filename == file.name,
                    Document.deleted_at.is_(None),
                )
            )
            if exists:
                if exists.content_hash != row["sha256"]:
                    raise RuntimeError(f"已有同名文档与本地内容不同，请通过版本更新处理：{file.name}")
                print(f"已存在：{file.name}", flush=True)
                continue
        with SessionLocal() as session, file.open("rb") as source:
            result = upload_document(
                session,
                source,
                filename=file.name,
                workspace_id=workspace_id,
                knowledge_base_id=base_id,
                user_id=owner_id,
                product_id=product_id,
            )
            print(f"已上传：{file.name} -> {result.document.id}", flush=True)
    status(False, root)


def status(retire: bool, root: Path = ROOT):
    """全部官方文档真实发布后才替换旧空间。"""
    if retire and root != ROOT:
        raise ValueError("自定义资料集不允许删除旧空间")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    ready = 0
    with SessionLocal() as session:
        owner_id = session.scalar(select(User.id).where(User.email == OWNER_EMAIL))
        for row in manifest:
            doc = session.scalar(
                select(Document)
                .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
                .join(Workspace, Workspace.id == Document.workspace_id)
                .where(
                    Workspace.owner_id == owner_id,
                    Workspace.name == row["workspace"],
                    Workspace.deleted_at.is_(None),
                    KnowledgeBase.name == row["knowledge_base"],
                    KnowledgeBase.deleted_at.is_(None),
                    Document.filename == Path(row["file"]).name,
                    Document.deleted_at.is_(None),
                )
            )
            version = session.get(DocumentVersion, doc.active_version_id) if doc and doc.active_version_id else None
            published = bool(version and version.status == "published")
            ready += published
            if not published:
                print("待发布：", row["file"])
        print(f"真实发布：{ready}/{len(manifest)}")
    if retire:
        if ready != len(manifest):
            raise RuntimeError("新资料尚未全部发布，保留旧空间")
        for workspace_id in OLD_IDS:
            with SessionLocal() as session:
                old = session.get(Workspace, workspace_id)
                if old is None or old.deleted_at:
                    continue
                if old.owner_id != owner_id:
                    raise RuntimeError("旧空间归属发生变化，停止替换")
            with SessionLocal() as session:
                manage_workspace(session, workspace_id=workspace_id, user_id=owner_id, delete=True)
            print("已软删除旧空间：", workspace_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["seed", "status", "retire-old"])
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    seed(args.root) if args.action == "seed" else status(args.action == "retire-old", args.root)
