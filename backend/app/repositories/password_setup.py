from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID
from redis import Redis


def setup_ticket_key(ticket:str)->str:
    digest = sha256(ticket.encode("utf-8")).hexdigest()
    return f"productdesk:auth:password-setup:{digest}"

def create_setup_ticket(client:Redis,user_id:UUID,*,ttl_seconds:int=300) -> str:
    if ttl_seconds <1:
        raise ValueError("设置密码凭证有效期必须大于等于1秒")

    ticket = token_urlsafe(32)

    created = client.set(
        setup_ticket_key(ticket),
        str(user_id),
        nx=True,
        ex=ttl_seconds
    )

    if not created:
        raise RuntimeError("设置密码凭证生成冲突,请重新申请")

    return ticket

def consume_setup_ticket(client:Redis,ticket:str) -> UUID | None:
    if len(ticket) != 43:
        return None

    user_id = client.getdel(setup_ticket_key(ticket))

    if user_id is None:
        return None

    return UUID(user_id)