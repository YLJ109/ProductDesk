"""真实模型验证只读选材；不依赖已退役的旧 Agent 执行器。"""

from sqlalchemy import select

from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.products.models.product import Product
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def select_test_scope(session, filters):
    """仅选择有有效资料、产品和管理员身份的空间。"""
    query = (
        select(Workspace.id, Membership.user_id, KnowledgeBase.id, Product.sku)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .join(User, User.id == Membership.user_id)
        .join(KnowledgeBase, KnowledgeBase.workspace_id == Workspace.id)
        .join(Document, Document.knowledge_base_id == KnowledgeBase.id)
        .join(DocumentVersion, DocumentVersion.id == Document.active_version_id)
        .join(Product, Product.workspace_id == Workspace.id)
        .where(
            Workspace.status == "active",
            Membership.status == "active",
            Membership.role.in_(["owner", "admin"]),
            User.status == "active",
            KnowledgeBase.deleted_at.is_(None),
            Document.deleted_at.is_(None),
            DocumentVersion.status == "published",
            Product.status == "active",
            (Document.product_id == Product.id) | Document.product_id.is_(None),
        )
        .order_by(Workspace.created_at.desc(), KnowledgeBase.created_at.desc(), Product.id)
    )
    for value, column in (
        (filters.workspace_id, Workspace.id),
        (filters.user_id, Membership.user_id),
        (filters.keyword, Product.sku),
    ):
        if value:
            query = query.where(column == value)
    row = session.execute(query.limit(1)).first()
    if row is None:
        raise RuntimeError("没有具备已发布资料、产品及管理员的可用测试范围")
    return dict(workspace_id=row[0], user_id=row[1], knowledge_base_id=row[2]), row[3]
