from uuid import UUID  # 文档、空间、知识库等编号的类型

from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.models.document import Document  # 文档表模型
from app.modules.knowledge.models.document_version import DocumentVersion  # 文档版本表模型
from sqlalchemy import func, select  # 统计数量、构造查询


def create_document(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    product_id: UUID | None,
    filename: str,
    content_hash: str,
    size_bytes: int,
) -> Document:
    """创建文档记录，事务由业务层统一提交。"""

    document = Document(
        workspace_id=workspace_id,  # 所属空间
        knowledge_base_id=knowledge_base_id,  # 所属知识库
        product_id=product_id,  # 关联产品，可以为空
        filename=filename,  # 展示用的原文件名
        content_hash=content_hash,  # 后端计算的文件摘要
        size_bytes=size_bytes,  # 实际文件大小，单位：字节
        active_version_id=None,  # 尚未发布，没有生效版本
    )

    session.add(document)  # 将记录加入当前数据库会话
    session.flush()  # 执行写入并取得编号，但尚未提交事务

    return document


def create_document_version(
    session: Session,
    *,
    document_id: UUID,
    object_key: str,
) -> DocumentVersion:
    """创建待处理版本，初始状态为已上传。"""

    version = DocumentVersion(
        document_id=document_id,  # 关联刚才创建的文档
        object_key=object_key,  # 原文件的存储标识，由存储模块生成
        status="uploaded",  # 文件已保存，尚未开始解析
    )

    session.add(version)
    session.flush()  # 取得版本编号，仍由业务层决定提交或回滚

    return version

def list_documents(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    offset: int,
    limit: int,
) -> list[Document]:
    """分页查询指定知识库中未删除的文档。"""

    statement = (
        select(Document)
        .where(
            Document.workspace_id == workspace_id,  # 限定当前空间
            Document.knowledge_base_id == knowledge_base_id,  # 限定知识库
            Document.deleted_at.is_(None),  # 排除已逻辑删除的文档
        )
        .order_by(
            Document.created_at.desc(),  # 新上传的排在前面
            Document.id.desc(),  # 创建时间相同时，保持稳定排序
        )
        .offset(offset)  # 跳过前面多少条
        .limit(limit)  # 最多返回多少条
    )

    return list(session.scalars(statement).all())


def count_documents(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
) -> int:
    """统计指定知识库中未删除的文档总数。"""

    statement = (select(func.count())
        .select_from(Document)  # 从文档表统计
        .where(
            Document.workspace_id == workspace_id,
            Document.knowledge_base_id == knowledge_base_id,
            Document.deleted_at.is_(None),
        )
    )

    return session.execute(statement).scalar_one()  # 取得唯一的统计结果