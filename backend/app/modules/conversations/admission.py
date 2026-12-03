"""生成入口的原子并发、分钟速率与空间每日轮次限额；Redis失败时关闭入口。"""

from uuid import UUID, uuid4

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.common.web.dependencies import CurrentUserDep, RedisDep, SessionDep
from app.core.config import get_settings
from app.modules.conversations import service

ACQUIRE = """
local now = tonumber(redis.call('TIME')[1])
local minute = math.floor(now / 60)
local day = math.floor(now / 86400)
local ur = KEYS[1] .. ':minute:' .. minute
local wr = KEYS[2] .. ':minute:' .. minute
local daily = KEYS[2] .. ':day:' .. day
for _,key in ipairs(KEYS) do redis.call('ZREMRANGEBYSCORE', key, '-inf', now) end
if redis.call('ZCARD',KEYS[1]) >= tonumber(ARGV[2]) or redis.call('ZCARD',KEYS[2]) >= tonumber(ARGV[3]) then return 1 end
if tonumber(redis.call('GET',ur) or '0') >= tonumber(ARGV[4]) or tonumber(redis.call('GET',wr) or '0') >= tonumber(ARGV[5]) then return 2 end
if tonumber(redis.call('GET',daily) or '0') >= tonumber(ARGV[6]) then return 3 end
for _,key in ipairs(KEYS) do redis.call('ZADD',key,now+tonumber(ARGV[7]),ARGV[1]);redis.call('EXPIRE',key,tonumber(ARGV[7])+1) end
for _,key in ipairs({ur,wr}) do redis.call('INCR',key);redis.call('EXPIRE',key,120) end
redis.call('INCR',daily);redis.call('EXPIRE',daily,86400+60)
return 0
"""
RELEASE = "for _,key in ipairs(KEYS) do redis.call('ZREM',key,ARGV[1]) end; return 1"


def require_capacity(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    conversation_id: UUID,
    current_user: CurrentUserDep,
    client: RedisDep,
    session: SessionDep,
):
    """先确认对话所有权，再占位；请求结束、失败和断开均释放并发槽。"""
    service.list_messages(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        conversation_id=conversation_id,
        user_id=current_user.id,
        limit=1,
    )
    settings = get_settings()
    keys = [f"productdesk:capacity:user:{current_user.id}", f"productdesk:capacity:workspace:{workspace_id}"]
    token = uuid4().hex
    try:
        result = client.eval(
            ACQUIRE,
            2,
            *keys,
            token,
            settings.chat_user_concurrency,
            settings.chat_workspace_concurrency,
            settings.chat_user_requests_per_minute,
            settings.chat_workspace_requests_per_minute,
            settings.chat_workspace_daily_turns,
            settings.chat_generation_timeout_seconds + 60,
        )
    except RedisError:
        raise HTTPException(503, "生成限额服务暂不可用，请稍后重试") from None
    if result:
        raise HTTPException(429, "已达到并发、请求频率或当日轮次限额，请稍后重试", headers={"Retry-After": "60"})
    try:
        yield
    finally:
        try:
            client.eval(RELEASE, 2, *keys, token)
        except RedisError:
            pass  # TTL回收失联槽位，绝不通过减计数造成负数或释放其他请求。
