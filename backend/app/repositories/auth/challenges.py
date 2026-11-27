"""拼图挑战、限流和一次性票据。"""

import json
from hashlib import sha256

from redis import Redis

from app.core.config import get_settings


def human_binding(email: str, prelogin_token: str) -> str:
    return sha256(f"{email}\n{prelogin_token}".encode("utf-8")).hexdigest()


def human_challenge_key(binding: str) -> str:
    return f"productdesk:auth:human:challenge:{binding}"


def human_ticket_key(token: str) -> str:
    return f"productdesk:auth:human:ticket:{sha256(token.encode('utf-8')).hexdigest()}"


def human_rate_key(scope: str, value: str) -> str:
    return f"productdesk:auth:human:rate:{scope}:{sha256(value.encode('utf-8')).hexdigest()}"


HUMAN_RATE_SCRIPT = """
local allowed = 1
for _, key in ipairs(KEYS) do
    local count = redis.call('INCR', key)
    if count == 1 then redis.call('EXPIRE', key, ARGV[2]) end
    if count > tonumber(ARGV[1]) then allowed = 0 end
end
return allowed
"""


def acquire_human_challenge_slot(
    client: Redis, email: str, prelogin_token: str, *, limit: int, window_seconds: int | None = None
) -> bool:
    if window_seconds is None:
        window_seconds = get_settings().human_rate_window_seconds
    return bool(
        client.eval(
            HUMAN_RATE_SCRIPT,
            2,
            human_rate_key("email", email),
            human_rate_key("browser", prelogin_token),
            limit,
            window_seconds,
        )
    )


def save_human_challenge(client: Redis, binding: str, challenge_id: str, target: int, *, ttl_seconds: int) -> None:
    seconds, microseconds = client.time()
    payload = {"id": challenge_id, "target": target, "created_ms": seconds * 1000 + microseconds // 1000, "attempts": 0}

    client.set(human_challenge_key(binding), json.dumps(payload), ex=ttl_seconds)


# 校验、计数、消耗挑战和签发票据必须原子完成。
VERIFY_HUMAN_SCRIPT = """
local raw = redis.call('GET', KEYS[1])
if not raw then return 'expired' end
local stored = cjson.decode(raw)
if stored.id ~= ARGV[1] then return 'expired' end
local now = redis.call('TIME')
local elapsed = tonumber(now[1]) * 1000 + math.floor(tonumber(now[2]) / 1000) - stored.created_ms
local duration = tonumber(ARGV[4])
stored.attempts = stored.attempts + 1
local valid = math.abs(stored.target - tonumber(ARGV[2])) <= tonumber(ARGV[3])
    and duration >= tonumber(ARGV[5]) and duration <= elapsed + 1000
    and elapsed >= tonumber(ARGV[5])
if valid then
    local issued = redis.call('SET', KEYS[2], ARGV[7], 'EX', ARGV[8], 'NX')
    if not issued then return 'invalid' end
    redis.call('DEL', KEYS[1])
    return 'ok'
end
if stored.attempts >= tonumber(ARGV[6]) then
    redis.call('DEL', KEYS[1])
    return 'exhausted'
end
redis.call('SET', KEYS[1], cjson.encode(stored), 'KEEPTTL')
return 'invalid'
"""


def verify_human_challenge(
    client: Redis,
    binding: str,
    challenge_id: str,
    distance: float,
    duration_ms: int,
    ticket: str,
    *,
    tolerance: int,
    min_duration_ms: int,
    max_attempts: int,
    ticket_ttl_seconds: int,
) -> str:
    return client.eval(
        VERIFY_HUMAN_SCRIPT,
        2,
        human_challenge_key(binding),
        human_ticket_key(ticket),
        challenge_id,
        distance,
        tolerance,
        duration_ms,
        min_duration_ms,
        max_attempts,
        binding,
        ticket_ttl_seconds,
    )


# 只有绑定匹配的请求可以消费票据。
CONSUME_HUMAN_TICKET_SCRIPT = """
local stored = redis.call('GET', KEYS[1])
if not stored or stored ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1])
return 1
"""


def consume_human_ticket(client: Redis, token: str, binding: str) -> bool:
    if len(token) != 43 or not token.isascii():
        return False

    return bool(client.eval(CONSUME_HUMAN_TICKET_SCRIPT, 1, human_ticket_key(token), binding))
