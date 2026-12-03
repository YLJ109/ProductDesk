import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse

from app.common.web.dependencies import CheckpointDep, CurrentUserDep, SessionDep
from app.modules.conversations import service as conversation_service
from app.modules.conversations.admission import require_capacity
from app.modules.conversations.schemas import (
    ConversationCreate,
    ConversationMode,
    ConversationPage,
    ConversationRead,
    ConversationRename,
    MessageCreate,
    MessagePage,
)
from app.modules.conversations.streaming import stream_turn

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/conversations", tags=["对话"])


@router.post("", response_model=ConversationRead, status_code=201, summary="新建对话")
def create_conversation(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    data: ConversationCreate,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
) -> ConversationRead:
    response.headers["Cache-Control"] = "no-store"

    # 创建人取登录身份，不接受前端指定。
    return conversation_service.create_conversation(
        session, data, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=current_user.id
    )


@router.get("", response_model=ConversationPage, summary="查询对话列表")
def list_conversations(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    mode: ConversationMode,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ConversationPage:
    response.headers["Cache-Control"] = "no-store"

    return conversation_service.list_conversations(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        mode=mode,
        page=page,
        page_size=page_size,
    )


@router.get("/{conversation_id}/messages", response_model=MessagePage, summary="读取历史消息")
def list_messages(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    after_position: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessagePage:
    response.headers["Cache-Control"] = "no-store"

    # Service 会检查对话所有权，以及当前知识库访问权限。
    return conversation_service.list_messages(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
        after_position=after_position,
        limit=limit,
    )


@router.post(
    "/{conversation_id}/messages/stream",
    dependencies=[Depends(require_capacity)],
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
    summary="发送对话消息",
)
def send_message(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    data: MessageCreate,
    current_user: CurrentUserDep,
    checkpointer: CheckpointDep,
) -> StreamingResponse:
    """传入检查点，消息保存后准备持久审批。"""
    events = stream_turn(
        data,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
        checkpointer=checkpointer,
    )
    return StreamingResponse(
        events, media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


@router.patch("/{conversation_id}", response_model=ConversationRead, summary="重命名本人对话")
def rename_conversation(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    data: ConversationRename,
    session: SessionDep,
    current_user: CurrentUserDep,
) -> ConversationRead:
    """问答和助手共用入口，身份不接受客户端覆盖。"""
    return conversation_service.manage_conversation(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
        title=data.title,
    )


@router.delete("/{conversation_id}", status_code=204, summary="删除本人对话")
def delete_conversation(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
) -> Response:
    """删除后保留必要业务记录，禁止后续读取和恢复。"""
    conversation_service.manage_conversation(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
        delete=True,
    )
    return Response(status_code=204)
