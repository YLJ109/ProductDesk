from hashlib import sha256

from uuid import uuid4

from redis import Redis

def cooldown_key(email_normalized:str)->str:

    digest = sha256(email_normalized.encode("utf-8")).hexdigest()

    return f"productdesk:login:cooldown:{digest}"

def acquire_send_slot(client:Redis,email_normalized:str,*,cooldown_seconds:int=60)->str | None:
    if cooldown_seconds < 1:
        raise ValueError("冷却时间必须大于等于 1 秒")

    key = cooldown_key(email_normalized)
    token = uuid4().hex

    acquired = client.set(key,token,nx=True,ex=cooldown_seconds)

    return token if acquired else None
