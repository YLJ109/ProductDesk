"""只读检查文档解析、索引和发布状态，不调用模型或修改数据。"""

import argparse
from uuid import UUID

from sqlalchemy import func, select, text

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knowledge-base-id", type=UUID, help="仅检查指定知识库")
    parser.add_argument("--limit", type=int, default=20, help="最近文档数量，默认 20")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("limit 须为 1～100")

    with SessionLocal() as session, session.begin():
        session.execute(text("SET TRANSACTION READ ONLY"))
        statement = select(Document).where(Document.deleted_at.is_(None))
        if args.knowledge_base_id:
            statement = statement.where(Document.knowledge_base_id == args.knowledge_base_id)
        documents = session.scalars(statement.order_by(Document.created_at.desc()).limit(args.limit)).all()
        if not documents:
            print("没有找到未删除的文档。请核对知识库编号和数据库配置。")
            return

        for document in documents:
            print(f"\n文档：{document.filename}")
            print(f"空间：{document.workspace_id} | 知识库：{document.knowledge_base_id}")
            print(f"生效版本：{document.active_version_id or '无（该文档不会参与检索）'}")
            versions = session.scalars(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document.id)
                .order_by(DocumentVersion.created_at.desc())
                .limit(3)
            ).all()
            for version in versions:
                count = session.scalar(
                    select(func.count())
                    .select_from(DocumentParentChunk)
                    .where(DocumentParentChunk.version_id == version.id)
                )
                jobs = session.scalars(select(Job).where(Job.document_version_id == version.id)).all()
                print(
                    f"  版本：{version.id} | 状态：{version.status} | 已有解析正文：{bool(version.parsed_object_key)}"
                )
                print(f"  父片段：{count} | 当前生效：{version.id == document.active_version_id}")
                for job in jobs:
                    print(
                        f"  {job.type}: {job.status} | 执行 {job.attempt} 次 | 错误：{job.error_code or '无'} | 任务：{job.id}"
                    )
                index = next((job for job in jobs if job.type == "index_document"), None)
                if version.parsed_object_key and index is None:
                    print("  定位：有解析正文，但没有索引任务；旧解析数据不会因新增代码自动补建任务。")
                elif index and index.status == "queued":
                    print("  定位：索引任务仍排队，需检查任务投递和索引 Worker。")
                elif index and index.status == "failed":
                    print("  定位：索引失败，需结合任务编号查看 Worker 异常。")
                elif index and index.status == "running":
                    print("  定位：索引正在执行，或执行中断后尚未收尾。")
                elif version.id == document.active_version_id and version.status == "published" and count:
                    print("  SQL 检索条件满足；若页面仍无结果，下一步检查 Milvus 集合、过滤和父编号关联。")
                else:
                    print("  此版本尚不满足生效、已发布且有父正文的检索条件。")
        print("\n只读检查完成；未检查 Milvus 命中，也未调用 Embedding 或对话模型。")


if __name__ == "__main__":
    main()
