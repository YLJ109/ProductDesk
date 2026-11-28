from uuid import uuid4

from app.core.redis_client import redis_client
from app.modules.auth.repositories.passwords import (
    consume_setup_ticket,
    create_setup_ticket,
    setup_ticket_key,
)


def main() -> None:
    user_id = uuid4()
    ticket = create_setup_ticket(redis_client, user_id)
    key = setup_ticket_key(ticket)

    try:
        # 原始凭证不直接出现在 Redis 键中。
        assert ticket not in key
        assert redis_client.get(key) == str(user_id)
        assert 0 < redis_client.ttl(key) <= 300
        print("凭证绑定用户及有效期验证通过")

        assert consume_setup_ticket(redis_client, ticket) == user_id

        # 第二次使用必须失败。
        assert consume_setup_ticket(redis_client, ticket) is None
        assert consume_setup_ticket(redis_client, "invalid") is None
        print("一次性使用和无效凭证拒绝验证通过")

    finally:
        try:
            redis_client.delete(key)
        finally:
            redis_client.close()


if __name__ == "__main__":
    main()
