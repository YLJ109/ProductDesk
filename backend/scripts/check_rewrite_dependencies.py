"""离线验证重写依赖，不连接数据库、Milvus 或云端模型。"""

from importlib.metadata import version

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool


class TestChatModel(FakeMessagesListChatModel):
    """使用固定消息模拟支持工具的模型。"""

    def bind_tools(self, tools, **kwargs):
        return self


def create_test_agent():
    """每次返回独立实例，避免测试间共享消息位置。"""

    @tool(response_format="content_and_artifact")
    def search_knowledge(query: str) -> tuple[str, dict]:
        """查询测试资料，同时返回供程序使用的来源。"""
        return "[1] 在知识库中上传文件。", {"source_id": "test-source", "query": query}

    model = TestChatModel(
        responses=[
            AIMessage(
                content="", tool_calls=[{"name": "search_knowledge", "args": {"query": "如何上传"}, "id": "test-call"}]
            ),
            AIMessage(content="进入知识库上传文件。[1]"),
        ]
    )
    return create_agent(
        model=model,
        tools=[search_knowledge],
        middleware=[
            ModelCallLimitMiddleware(run_limit=4, exit_behavior="error"),
            ToolCallLimitMiddleware(run_limit=6, exit_behavior="error"),
        ],
    )


def main():
    for package in ("langchain", "langgraph", "langchain-core", "langchain-openai", "langchain-milvus", "pymilvus"):
        print(f"{package}=={version(package)}")

    values = {"messages": [{"role": "user", "content": "如何上传？"}]}
    result = create_test_agent().invoke(values)
    messages = result["messages"]
    assert messages[-1].content == "进入知识库上传文件。[1]"
    tool_result = next(message for message in messages if isinstance(message, ToolMessage))
    assert tool_result.artifact == {"source_id": "test-source", "query": "如何上传"}
    print("通过：官方 Agent 完成模型→工具→回答，结构化来源保留")

    updates = list(create_test_agent().stream(values, stream_mode="updates"))
    assert any("tools" in update for update in updates)
    model_updates = [update["model"] for update in updates if "model" in update]
    assert model_updates[-1]["messages"][-1].content == "进入知识库上传文件。[1]"
    print("通过：官方执行步骤流可消费；未验证真实模型逐字输出")
    print("离线验证完成；未验证项目全部依赖、数据库、权限或真实模型")


if __name__ == "__main__":
    main()
