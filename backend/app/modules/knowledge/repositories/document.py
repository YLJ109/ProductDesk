from uuid import UUID  # 文档、空间、知识库等编号的类型

from sqlalchemy import func, select, update  # 统计、查询、更新
from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.models.document import Document  # 文档表模型
from app.modules.knowledge.models.document_version import DocumentVersion  # 文档版本表模型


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


def create_document_version(session: Session, *, document_id: UUID, object_key: str) -> DocumentVersion:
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
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, offset: int, limit: int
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


def count_documents(session: Session, *, workspace_id: UUID, knowledge_base_id: UUID) -> int:
    """统计指定知识库中未删除的文档总数。"""

    statement = (
        select(func.count())
        .select_from(Document)  # 从文档表统计
        .where(
            Document.workspace_id == workspace_id,
            Document.knowledge_base_id == knowledge_base_id,
            Document.deleted_at.is_(None),
        )
    )

    return session.execute(statement).scalar_one()  # 取得唯一的统计结果


def get_document_version(session: Session, *, workspace_id: UUID, version_id: UUID) -> DocumentVersion | None:
    """查询当前空间中未删除文档的指定版本。"""
    statement = select(DocumentVersion).join(Document, Document.id == DocumentVersion.document_id)  # 通过文档确认归属
    statement = statement.where(
        Document.workspace_id == workspace_id, DocumentVersion.id == version_id
    )  # 限定空间和版本
    statement = statement.where(Document.deleted_at.is_(None))  # 排除已删除文档
    return session.scalar(statement)  # 不存在时返回 None


def attach_parsed_content(
    session: Session, *, workspace_id: UUID, version_id: UUID, object_key: str, parser_version: str
) -> bool:
    """关联解析产物；调用方须在同一事务先完成当前轮次任务，关联失败时回滚。"""
    document_ids = select(Document.id).where(
        Document.workspace_id == workspace_id, Document.deleted_at.is_(None)
    )  # 当前空间的有效文档编号
    statement = update(DocumentVersion).where(
        DocumentVersion.id == version_id, DocumentVersion.document_id.in_(document_ids)
    )
    statement = statement.where(
        DocumentVersion.status == "parsing", DocumentVersion.parsed_object_key.is_(None)
    )  # 防止覆盖已有产物
    statement = statement.values(
        parsed_object_key=object_key, parser_version=parser_version
    )  # 结果存储标识、解析器版本
    statement = statement.returning(DocumentVersion.id)
    return session.scalar(statement) is not None  # 返回是否关联成功，不提交事务


def mark_document_parsing(session: Session, *, workspace_id: UUID, version_id: UUID) -> bool:
    """将已上传版本改为解析中，事务由业务层提交。"""
    document_ids = select(Document.id).where(
        Document.workspace_id == workspace_id,
        Document.deleted_at.is_(None),  # 排除已删除文档
    )
    statement = update(DocumentVersion).where(
        DocumentVersion.id == version_id,
        DocumentVersion.document_id.in_(document_ids),  # 限定当前空间的有效文档
        DocumentVersion.status == "uploaded",  # 只允许从已上传状态开始
        DocumentVersion.parsed_object_key.is_(None),  # 尚未关联解析产物
    )
    statement = statement.values(status="parsing")  # 改为解析中
    statement = statement.returning(DocumentVersion.id)
    return session.scalar(statement) is not None  # 返回是否更新成功


def mark_document_parse_failed(session: Session, *, workspace_id: UUID, version_id: UUID) -> bool:
    """将解析中的版本标记为失败，事务由业务层提交。"""
    document_ids = select(Document.id).where(
        Document.workspace_id == workspace_id,
        Document.deleted_at.is_(None),  # 排除已删除文档
    )
    statement = update(DocumentVersion).where(
        DocumentVersion.id == version_id,
        DocumentVersion.document_id.in_(document_ids),  # 限定所属空间
        DocumentVersion.status == "parsing",  # 只处理正在解析的版本
        DocumentVersion.parsed_object_key.is_(None),  # 不覆盖已有解析结果
    )
    statement = statement.values(status="failed")  # 文档版本标记为失败
    statement = statement.returning(DocumentVersion.id)
    return session.scalar(statement) is not None  # 返回是否更新成功


def get_document_by_id(session: Session, *, workspace_id: UUID, document_id: UUID) -> Document | None:
    """查询当前空间中未删除的指定文档。"""
    statement = select(Document).where(
        Document.id == document_id,  # 指定文档编号
        Document.workspace_id == workspace_id,  # 限定所属空间
        Document.deleted_at.is_(None),  # 排除已删除文档
    )
    return session.scalar(statement)  # 不存在或不可访问时返回 None


def list_document_versions(session: Session, *, workspace_id: UUID, document_id: UUID) -> list[DocumentVersion]:
    """查询有效文档的最近 100 个版本，访问权限由业务层检查。"""
    statement = select(DocumentVersion).join(Document, Document.id == DocumentVersion.document_id)
    statement = statement.where(
        Document.workspace_id == workspace_id,  # 限定当前空间
        Document.id == document_id,  # 限定指定文档
        Document.deleted_at.is_(None),  # 排除已删除文档
    )
    statement = statement.order_by(DocumentVersion.created_at.desc(), DocumentVersion.id.desc())
    return list(session.scalars(statement.limit(100)).all())  # 最新版本在前，最多返回 100 条


def reset_failed_document_parse(session: Session, *, workspace_id: UUID, version_id: UUID) -> bool:
    """将失败且无解析产物的版本恢复为已上传，不提交事务。"""
    document_ids = select(Document.id).where(
        Document.workspace_id == workspace_id,  # 限定当前空间
        Document.deleted_at.is_(None),  # 排除已删除文档
        Document.active_version_id.is_distinct_from(version_id),  # 不能重置当前生效版本
    )
    statement = update(DocumentVersion).where(
        DocumentVersion.id == version_id,
        DocumentVersion.document_id.in_(document_ids),  # 版本必须属于有效文档
        DocumentVersion.status == "failed",  # 只允许重置失败版本
        DocumentVersion.parsed_object_key.is_(None),  # 已有解析产物时拒绝重置
    )
    statement = statement.values(
        status="uploaded",  # 回到等待解析的初始状态
        parser_version=None,  # 清除上次解析器记录
    )
    statement = statement.returning(DocumentVersion.id)
    return session.scalar(statement) is not None
