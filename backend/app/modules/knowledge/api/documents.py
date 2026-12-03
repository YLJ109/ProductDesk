from typing import Annotated  # 给参数附加文件、表单和依赖声明
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.knowledge.schemas.document import (
    DocumentListResponse,
    DocumentPreviewResponse,
    DocumentRead,
    DocumentRename,
    DocumentUploadResponse,
    DocumentVersionRead,
)
from app.modules.knowledge.services import document as document_service
from app.modules.knowledge.services.management import manage_resource

router = APIRouter(prefix="/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/documents", tags=["文档"])


@router.post("", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED, summary="上传文档")
def upload_document(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    file: Annotated[UploadFile, File(description="TXT、Markdown 或 PDF 文件")],
    product_id: Annotated[UUID | None, Form(description="关联产品编号；不关联时省略")] = None,
) -> DocumentUploadResponse:

    return document_service.upload_document(
        session,
        file.file,
        filename=file.filename,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        product_id=product_id,
    )


@router.get("", response_model=DocumentListResponse, summary="查询文档列表")
def list_documents(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    q: str = Query("", max_length=100),
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="每页条数，最多 100")] = 10,
) -> DocumentListResponse:
    return document_service.list_documents(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        **({"q": q} if q else {}),
    )


@router.get(
    "/{document_id}/versions/{version_id}/preview",
    response_model=DocumentPreviewResponse,
    summary="预览指定版本的解析正文",
)
def preview_document(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    document_id: UUID,
    version_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
) -> DocumentPreviewResponse:
    response.headers["Cache-Control"] = "no-store"  # 正文不保存到浏览器或代理缓存
    return document_service.get_document_preview(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        version_id=version_id,
        user_id=current_user.id,  # 使用登录身份，不接受客户端指定用户
    )


@router.get("/{document_id}/versions", response_model=list[DocumentVersionRead], summary="查询文档版本列表")
def list_document_versions(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    document_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
) -> list[DocumentVersionRead]:
    response.headers["Cache-Control"] = "no-store"  # 每次读取当前权限与版本信息
    return document_service.list_document_versions(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        user_id=current_user.id,  # 使用当前登录用户
    )


@router.patch("/{document_id}", response_model=DocumentRead, summary="重命名文档展示名称")
def rename_document(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    document_id: UUID,
    data: DocumentRename,
    session: SessionDep,
    current_user: CurrentUserDep,
):
    """更新显示信息，不重新解析或生成向量。"""
    return manage_resource(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        user_id=current_user.id,
        name=data.name,
    )


@router.delete("/{document_id}", status_code=204, summary="逻辑删除文档")
def delete_document(
    workspace_id: UUID, knowledge_base_id: UUID, document_id: UUID, session: SessionDep, current_user: CurrentUserDep
):
    """失效作业与检索入口，原文件暂保留。"""
    manage_resource(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        user_id=current_user.id,
        delete=True,
    )
    return Response(status_code=204)
