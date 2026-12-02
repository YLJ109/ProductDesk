"""统一注册模型，供 API、Worker 和 Alembic 使用。"""

from app.modules.agent.models import AgentRun  # noqa: F401
from app.modules.auth.models.user import User  # noqa: F401
from app.modules.conversations.models.conversation import Conversation  # noqa: F401
from app.modules.conversations.models.message import Message  # noqa: F401
from app.modules.conversations.models.model_call import ModelCallRecord  # noqa: F401
from app.modules.knowledge.models.document import Document  # noqa: F401
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk  # noqa: F401
from app.modules.knowledge.models.document_version import DocumentVersion  # noqa: F401
from app.modules.knowledge.models.job import Job  # noqa: F401
from app.modules.knowledge.models.knowledge_base import KnowledgeBase  # noqa: F401
from app.modules.platform.models import ModelConfiguration, PlatformAuditLog  # noqa: F401
from app.modules.products.models.product import Product  # noqa: F401
from app.modules.tickets.models.ticket import Ticket  # noqa: F401
from app.modules.tickets.models.ticket_activity import TicketActivity  # noqa: F401
from app.modules.tickets.models.ticket_draft import TicketDraft  # noqa: F401
from app.modules.workspaces.models.audit import WorkspaceAuditLog  # noqa: F401
from app.modules.workspaces.models.invitation import Invitation  # noqa: F401
from app.modules.workspaces.models.membership import Membership  # noqa: F401
from app.modules.workspaces.models.workspace import Workspace  # noqa: F401
