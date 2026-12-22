import json
from threading import Lock
from uuid import UUID

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.core.config import get_settings
from app.core.prompts import get_prompt
from app.db.session import SessionLocal
from app.modules.agent.exceptions import AgentError
from app.modules.agent.schemas import PrepareTicketInput
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseSearchHit
from app.modules.knowledge.services import retrieval as retrieval_service
from app.modules.products.services import product as product_service
from app.modules.rag.grounding import numbered_paragraphs
from app.modules.tickets.services.draft import save_ticket_draft


class SearchKnowledgeInput(BaseModel):
    """知识库检索工具的输入参数."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(
        min_length=1,
        max_length=get_settings().chat_input_max_chars,
        description=get_prompt("field_search_knowledge_input_query"),
    )
    top_k: int = Field(default=5, ge=1, le=10, description=get_prompt("field_search_knowledge_input_top_k"))


class GetProductInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID = Field(description=get_prompt("field_get_product_input_product_id"))


class SearchProductsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    keyword: str = Field(min_length=1, max_length=100, description=get_prompt("field_search_products_input_keyword"))
    limit: int = Field(default=5, ge=1, le=10, description=get_prompt("field_search_products_input_limit"))


def create_product_tools(*, workspace_id: UUID, user_id: UUID, scoped_product_id: UUID | None = None) -> list[BaseTool]:
    @tool("get_product", description=get_prompt("tool_get_product"), args_schema=GetProductInput)
    def get_product(product_id: UUID) -> dict:
        """根据产品数据库 ID 查询当前工作空间内的产品详情。"""
        if scoped_product_id is not None and product_id != scoped_product_id:
            raise AgentError("当前会话仅查询选定产品，请新建对话切换产品")
        with SessionLocal() as session:
            product = product_service.get_product_by_id(session, product_id, workspace_id=workspace_id, user_id=user_id)
            return product.model_dump(mode="json")

    @tool("search_products", description=get_prompt("tool_search_products"), args_schema=SearchProductsInput)
    def search_products(keyword: str, limit: int = 5) -> list[dict]:
        """按名称SKU搜索当前空间的产品,包含归档产品,不确定产品ID时使用"""
        with SessionLocal() as session:
            if scoped_product_id is not None:
                product = product_service.get_product_by_id(
                    session, scoped_product_id, workspace_id=workspace_id, user_id=user_id
                )
                return [product.model_dump(mode="json")]
            products = product_service.search_products(
                session, workspace_id=workspace_id, user_id=user_id, keyword=keyword, limit=limit
            )
            return [product.model_dump(mode="json") for product in products]

    return [get_product, search_products]


def create_knowledge_tools(
    *,
    workspace_id: UUID,
    user_id: UUID,
    knowledge_base_id: UUID,
    sources: retrieval_service.SourceCollector | None = None,
    select_paragraphs: bool = False,
    scoped_product_id: UUID | None = None,
) -> list[BaseTool]:
    collector = (
        sources if sources is not None else retrieval_service.SourceCollector(get_settings().rag_context_max_chars)
    )

    @tool(
        "search_knowledge",
        description=get_prompt("tool_search_knowledge"),
        args_schema=SearchKnowledgeInput,
        response_format="content_and_artifact",
    )
    def search_knowledge(query: str, top_k: int = 5) -> tuple[str, dict]:
        """检索当前知识库的已发布资料，返回相关正文和来源编号；无结果时返回空列表。"""
        with SessionLocal() as session:
            parents = retrieval_service.search_parent_chunks(
                session,
                workspace_id=workspace_id,
                knowledge_base_id=knowledge_base_id,
                user_id=user_id,
                query=query,
                top_k=top_k,
                **({"product_id": scoped_product_id} if scoped_product_id else {}),
            )
            selected = collector.collect([KnowledgeBaseSearchHit.model_validate(parent) for parent in parents])
            content = retrieval_service.format_sources(selected) or "没有找到相关资料。"
            if selected and select_paragraphs:
                content = json.dumps(
                    {
                        "sources": [
                            {"number": s.number, "title": s.title, "paragraphs": numbered_paragraphs(s.content)}
                            for s in selected
                        ]
                    },
                    ensure_ascii=False,
                )
            elif selected and sources is None:
                evidence = "\n".join(f"[{source.number}] evidence_id={source.id}" for source in selected)
                content += "\n\n" + get_prompt("tool_evidence_instruction").format(evidence=evidence)
            return content, {"sources": collector.snapshot()}

    return [search_knowledge]


class TicketSelection(GetProductInput):
    subject: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2000)
    source_numbers: list[StrictInt] = Field(default_factory=list, max_length=10)


def create_ticket_tools(
    *,
    workspace_id: UUID,
    user_id: UUID,
    knowledge_base_id: UUID,
    scoped_product_id: UUID | None = None,
    sources: retrieval_service.SourceCollector | None = None,
) -> list[BaseTool]:
    """创建保存售后草稿的工具，不开放正式建单能力。"""

    lock = Lock()
    cached_data = None
    cached_result = None

    @tool(
        "prepare_ticket",
        description=get_prompt("tool_prepare_ticket"),
        args_schema=TicketSelection if sources is not None else PrepareTicketInput,
        response_format="content_and_artifact",
        return_direct=True,
    )
    def prepare_ticket(
        product_id: UUID,
        subject: str,
        description: str,
        evidence_ids: list[UUID] | None = None,
        source_numbers: list[int] | None = None,
    ) -> tuple[str, dict]:
        """整理并保存售后草稿；尚未创建售后单，需要用户后续确认。"""
        nonlocal cached_data, cached_result
        if scoped_product_id is not None and product_id != scoped_product_id:
            raise AgentError("草稿产品必须与当前会话产品一致")
        if sources is not None:
            available = {s["number"]: UUID(s["id"]) for s in sources.snapshot()}
            try:
                evidence_ids = [available[n] for n in source_numbers or []]
            except KeyError:
                raise AgentError("草稿引用不属于本轮检索结果，请重新检索后再整理草稿。") from None
        data = PrepareTicketInput(
            product_id=product_id,
            subject=subject,
            description=description,
            evidence_ids=list(dict.fromkeys(evidence_ids or [])),
        )

        # 同一轮模型即使并行重复调用，也只保存一份相同草稿。
        with lock:
            if cached_result is not None:
                if data != cached_data:
                    raise AgentError("一轮对话只能整理一份售后草稿，请确认后再提交新的问题")
                return cached_result
            with SessionLocal() as session:
                saved = save_ticket_draft(
                    session, data, workspace_id=workspace_id, user_id=user_id, knowledge_base_id=knowledge_base_id
                )
            draft = {**data.model_dump(mode="json"), **saved.model_dump(mode="json"), "status": "draft"}
            cached_data = data
            cached_result = ("售后草稿已整理，尚未创建售后单。", {"draft": draft})
            return cached_result

    return [prepare_ticket]
