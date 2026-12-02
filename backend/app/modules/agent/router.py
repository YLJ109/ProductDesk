import logging
from uuid import UUID

from fastapi import APIRouter, Response

from app.common.web.dependencies import CheckpointDep, CurrentUserDep, SessionDep
from app.modules.agent import run_service
from app.modules.agent.approval import prepare_message_approval, resume_approval
from app.modules.agent.schemas import AgentApprovalResult, AgentRunCreate, AgentRunRead, AgentRunResume

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/agent", tags=["智能助手"])


@router.get("/conversations/{conversation_id}/runs/{run_id}", response_model=AgentRunRead, summary="读取助手执行状态")
def get_agent_run(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    run_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
) -> AgentRunRead:
    """执行编号只用于定位，访问权限由 Service 检查。"""
    response.headers["Cache-Control"] = "no-store"
    return run_service.get_run(
        session,
        run_id=run_id,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )


@router.post(
    "/conversations/{conversation_id}/runs/{run_id}/resume",
    response_model=AgentApprovalResult,
    summary="确认或取消助手草稿",
)
async def resume_agent_run(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    run_id: UUID,
    data: AgentRunResume,
    current_user: CurrentUserDep,
    checkpointer: CheckpointDep,
    response: Response,
) -> AgentApprovalResult:
    """只接收决定与版本，不允许替换服务端绑定的草稿。"""
    response.headers["Cache-Control"] = "no-store"
    return await resume_approval(
        checkpointer,
        data,
        run_id=run_id,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )


@router.post(
    "/conversations/{conversation_id}/approval", response_model=AgentRunRead, summary="准备或找回消息关联的审批"
)
async def prepare_agent_run(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    data: AgentRunCreate,
    current_user: CurrentUserDep,
    checkpointer: CheckpointDep,
    response: Response,
) -> AgentRunRead:
    """只接受消息请求编号，草稿编号由后端从消息中读取。"""
    response.headers["Cache-Control"] = "no-store"
    return await prepare_message_approval(
        checkpointer,
        request_id=data.request_id,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
