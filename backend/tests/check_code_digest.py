from uuid import uuid4

from app.common.utils.security import code_digest, generate_code
from app.core.redis_client import redis_client
from app.modules.auth.repositories.codes import challenge_key, save_code_digest

email = f"check-{uuid4().hex}@example.com"
key = challenge_key(email)

try:
    code = generate_code()
    assert len(code) == 6
    assert code.isascii() and code.isdigit()

    digest = code_digest(email, code)
    assert len(digest) == 64
    assert digest == code_digest(email, code)

    # 改变邮箱或验证码，摘要应不同。
    different_code = "000001" if code == "000000" else "000000"
    assert digest != code_digest(email, different_code)
    assert digest != code_digest("another@example.com", code)
    print("验证码生成与摘要绑定验证通过")

    save_code_digest(redis_client, email, digest)
    assert redis_client.get(key) == digest
    assert 0 <= redis_client.ttl(key) <= 300
    print("Redis 摘要保存和有效期验证通过")

finally:
    try:
        redis_client.delete(key)
    finally:
        redis_client.close()
