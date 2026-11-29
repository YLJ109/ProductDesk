"""只读检查解析任务与正文产物，不发送队列消息或调用云端。"""

import argparse
import re
from time import time
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.integrations.exceptions import FileStorageError
from app.integrations.storage import read_parsed_content
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.rag.schemas import ParsedDocument


def inspect_result(status: str, object_key: str | None, parser_version: str | None) -> tuple[bool, str]:
    """返回是否通过和摘要；排队、失败等状态不能算解析验收成功。"""
    if status != "succeeded":
        return False, "尚未解析成功"  # 不把正常排队误报为正文已完成
    if not object_key or not parser_version:
        return False, "成功任务缺少正文关联或解析器版本"
    try:
        parsed = ParsedDocument.model_validate_json(read_parsed_content(object_key))
    except (FileStorageError, ValidationError):
        return False, "正文不可读取或格式无效"  # 不输出内部路径或正文内容
    if parsed.parser_version != parser_version:
        return False, "正文与数据库的解析器版本不一致"
    characters = sum(len(block.text.strip()) for block in parsed.blocks)  # 去除空白后计算正文字符数
    if not characters:
        return False, "正文只有空白字符"
    return True, f"正文有效，文本块 {len(parsed.blocks)}，字符数 {characters}"


def inspect_storage(*, grace_seconds: int = 86400) -> list[str]:
    """只报告缺失引用和超过宽限期的未引用文件，不自动删除。"""
    root = get_settings().storage_root.resolve()
    with SessionLocal() as session:
        rows = session.execute(select(DocumentVersion.object_key, DocumentVersion.parsed_object_key)).all()
        referenced = {key for row in rows for key in row if key}
    issues = []
    for key in referenced:
        if re.fullmatch(r"(?:documents/[0-9a-f]{32}/source|parsed/[0-9a-f-]+/[0-9a-f]+\.json)", key) is None:
            issues.append("数据库存在格式异常的存储标识，请人工核对")
            continue
        path = (root / key).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            issues.append(f"引用文件缺失或路径异常：{key}")
    cutoff = time() - grace_seconds
    for pattern in ("documents/*/source", "parsed/*/*.json"):
        for path in root.glob(pattern):
            if not path.resolve().is_relative_to(root) or path.is_symlink():
                continue
            key = path.relative_to(root).as_posix()
            try:
                old = path.stat().st_mtime <= cutoff
            except FileNotFoundError:
                continue  # 并发清理已移除
            if key not in referenced and old:
                issues.append(f"超过宽限期的未引用文件（需人工确认）：{key}")
    return issues


def main() -> None:
    parser = argparse.ArgumentParser(description="检查本机解析结果；不会写数据库、重试任务或调用 MinerU")
    parser.add_argument("--job-id", type=UUID, help="指定任务编号；省略时检查最近的解析任务")
    parser.add_argument("--limit", type=int, default=10, help="最多检查条数，默认 10，范围 1～100")
    parser.add_argument("--storage-audit", action="store_true", help="只读核对文件引用，未引用文件须超过 24 小时才报告")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("检查条数须为 1～100")

    if args.storage_audit:
        try:
            issues = inspect_storage()
        except (SQLAlchemyError, OSError):
            parser.exit(1, "文件对账失败，请检查数据库或存储目录\n")
        for issue in issues:
            print(issue)
        print(f"文件对账完成：{len(issues)} 项待核对；未删除任何文件")
        if issues:
            raise SystemExit(1)
        return

    statement = select(
        Job.id,
        Job.status,
        Job.workspace_id,
        Job.attempt,
        DocumentVersion.id.label("version_id"),
        DocumentVersion.parsed_object_key,
        DocumentVersion.parser_version,
        Document.workspace_id.label("document_workspace_id"),
        Document.deleted_at,
    ).outerjoin(DocumentVersion, DocumentVersion.id == Job.document_version_id)
    statement = statement.outerjoin(Document, Document.id == DocumentVersion.document_id)
    statement = statement.where(Job.type == "parse_document").order_by(Job.created_at.desc(), Job.id.desc())
    if args.job_id:
        statement = statement.where(Job.id == args.job_id)
    try:
        with SessionLocal() as session:
            rows = session.execute(statement.limit(args.limit)).mappings().all()
    except SQLAlchemyError:
        print("数据库读取失败，请检查数据库服务和配置")  # 不回显连接串或凭据
        raise SystemExit(1) from None

    if not rows:
        print("没有匹配的解析任务，本次不能确认解析闭环")
        raise SystemExit(1)
    passed = 0
    for row in rows:  # 查询会话已关闭，再读取文件，避免长时间占用数据库连接
        valid_scope = row["workspace_id"] == row["document_workspace_id"] and row["deleted_at"] is None
        if not valid_scope:
            ok, detail = False, "文档关联无效、跨空间或已删除"
        else:
            ok, detail = inspect_result(row["status"], row["parsed_object_key"], row["parser_version"])
        passed += int(ok)
        print(f"任务 {row['id']} | {row['status']} | 执行 {row['attempt']} 次 | {detail}")
    print(f"检查 {len(rows)} 项，解析产物通过 {passed} 项；这是本机快照，不代表页面和队列均已验收")
    if passed != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
