from app.common.exceptions.base import BusinessError


class AgentError(BusinessError):
    """智能助手业务异常。"""


class AgentLimitError(AgentError):
    """模型或工具调用达到限制。"""


class AgentUnavailableError(AgentError):
    """模型服务暂时不可用。"""


class AgentRunNotFoundError(BusinessError):
    """执行不存在，或当前用户无权访问。"""


class AgentRunConflictError(BusinessError):
    """当前执行状态、版本或会话模式不允许操作。"""
