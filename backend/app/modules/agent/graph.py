from langchain_core.messages import AIMessage, SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, interrupt

from app.core.config import get_settings
from app.core.prompts import get_prompt
from app.modules.agent.exceptions import AgentLimitError, AgentRunConflictError
from app.modules.agent.schemas import AgentApprovalState, AgentIntent, AgentRoute, AgentRunResume
from app.modules.rag.answer import create_chat_model

ROUTER_PROMPT = get_prompt("agent_router")

CHAT_PROMPT = get_prompt("agent_chat")


class AgentGraphState(MessagesState):
    intent: AgentIntent


def create_business_graph(business_nodes: dict, *, checkpointer=None):
    required = {"product", "knowledge", "ticket"}
    if set(business_nodes) != required:
        raise ValueError("必须提供 product、knowledge、ticket 三个业务节点")
    model_call_limit = get_settings().agent_model_call_limit
    model = create_chat_model()
    route_model = model.with_structured_output(AgentRoute)

    async def router_node(state: AgentGraphState) -> Command[AgentIntent]:
        """根据当前问题和历史选择一个节点。"""
        route = await route_model.ainvoke([SystemMessage(content=ROUTER_PROMPT), *state["messages"]])
        return Command(update={"intent": route.intent}, goto=route.intent)

    async def chichat_node(state: AgentGraphState) -> dict:
        """路由已消耗一次调用，闲聊回答需要剩余预算。"""
        if model_call_limit < 2:
            raise AgentLimitError("模型调用已达上限，请缩小问题范围")

        answer = await model.ainvoke([SystemMessage(content=CHAT_PROMPT), *state["messages"]])
        return {"messages": [answer]}

    def clarify_node(state: AgentGraphState) -> dict:
        """无法判断诉求时,请用户补充信息"""
        return {"messages": [AIMessage(content="你想查询产品,查找资料,还是整理稍后申请?请补充具体问题")]}

    builder = StateGraph(AgentGraphState)
    builder.add_node("router", router_node)
    builder.add_node("chitchat", chichat_node)
    builder.add_node("clarify", clarify_node)
    for name, node in business_nodes.items():
        builder.add_node(name, node)

    builder.add_edge(START, "router")
    for name in ("chitchat", "product", "knowledge", "ticket", "clarify"):
        builder.add_edge(name, END)
    return builder.compile(checkpointer=checkpointer)


def create_approval_graph(checkpointer):
    """使用官方检查点暂停，恢复时校验决定与草稿版本。"""
    if checkpointer is None:
        raise ValueError("确认流程必须提供检查点存储")

    def approval_node(state: AgentApprovalState) -> dict:
        """暂停前不创建售后单，恢复时只接收决定。"""
        decision = interrupt(
            {"draft_id": str(state.draft_id), "draft_version": state.draft_version}, response_schema=AgentRunResume
        )
        if decision.draft_version != state.draft_version:
            raise AgentRunConflictError("确认版本与等待中的草稿版本不一致")
        return {"decision": decision.decision}

    builder = StateGraph(AgentApprovalState)
    builder.add_node("approval", approval_node)
    builder.add_edge(START, "approval")
    builder.add_edge("approval", END)
    return builder.compile(checkpointer=checkpointer)
