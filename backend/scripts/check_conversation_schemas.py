"""检查对话接口的数据校验，不连接数据库。"""

from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError

from app.modules.conversations.schemas import ConversationCreate, ConversationRead, MessageRead


def main():
    data = ConversationCreate(mode="knowledge", title="  入库问题  ")
    assert data.title == "入库问题"
    assert ConversationCreate(mode="agent").title == "新对话"
    print("通过：两种模式、默认标题与空白清理")

    for values in (
        {"mode": "other"},
        {"mode": "agent", "title": " "},
        {"mode": "agent", "title": "字" * 101},
        {"mode": "agent", "created_by": str(uuid4())},
    ):
        try:
            ConversationCreate(**values)
        except ValidationError:
            continue
        raise AssertionError(f"应拒绝输入：{values}")
    print("通过：拒绝非法模式、空标题、超长标题与客户端指定创建人")

    now = datetime.now(timezone.utc)
    conversation = ConversationRead(
        id=uuid4(),
        workspace_id=uuid4(),
        knowledge_base_id=uuid4(),
        mode="knowledge",
        title="新对话",
        created_at=now,
        updated_at=now,
    )
    assert isinstance(conversation.model_dump(mode="json")["id"], str)
    for status in ("generating", "completed", "stopped", "failed"):
        message = MessageRead(
            id=uuid4(),
            request_id=uuid4(),
            position=1,
            role="assistant",
            content="# 回答",
            status=status,
            created_at=now,
            updated_at=now,
        )
        assert message.content == "# 回答"
        assert "sources" not in message.model_dump()
    print("通过：编号可序列化，四种消息状态保留 Markdown 原文")
    print("仅数据格式检查通过；未验证接口、权限或消息持久化")


if __name__ == "__main__":
    main()
