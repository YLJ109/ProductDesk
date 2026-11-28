# ThreadPoolExecutor（线程池）：同时发起多个校验请求。
from concurrent.futures import ThreadPoolExecutor

# uuid4：生成随机测试邮箱，避免影响其他数据。
from uuid import uuid4

# Service（业务层）：计算邮箱与验证码绑定的 HMAC 摘要。
from app.common.utils.security import code_digest
from app.core.redis_client import redis_client
from app.modules.auth.repositories.codes import (
    attempts_key,
    challenge_key,
    save_code_digest,
    verify_code_digest,
)

# Repository（数据操作层）：保存、校验验证码摘要和生成键。


def main() -> None:
    # 每次运行使用不同邮箱，只操作本次测试数据。
    email = f"check-{uuid4().hex}@example.com"
    code_key = challenge_key(email)
    error_key = attempts_key(email)

    # 固定验证码仅用于测试，不用于真实登录验证码生成。
    correct_digest = code_digest(email, "012345")
    wrong_digest = code_digest(email, "999999")

    try:
        # ① 正确验证码只能成功一次。
        save_code_digest(redis_client, email, correct_digest)

        assert verify_code_digest(redis_client, email, correct_digest) == "ok"
        assert verify_code_digest(redis_client, email, correct_digest) == "missing"
        assert redis_client.get(code_key) is None
        assert redis_client.get(error_key) is None

        print("一次性使用验证通过")

        # ② 前四次输错仍可尝试，第五次输错销毁验证码。
        save_code_digest(redis_client, email, correct_digest)

        for expected_count in range(1, 5):
            assert verify_code_digest(redis_client, email, wrong_digest) == "invalid"

            # Redis 读取结果是字符串，转换为整数后比较。
            assert int(redis_client.get(error_key)) == expected_count

            # 错误次数键不能成为永久键，必须有过期时间。
            assert redis_client.pttl(error_key) > 0
            assert redis_client.pttl(code_key) > 0

        assert verify_code_digest(redis_client, email, wrong_digest) == "exhausted"

        # 达到上限后，即使提交正确验证码也不能成功。
        assert verify_code_digest(redis_client, email, correct_digest) == "missing"

        print("五次错误后失效验证通过")

        # ③ 保存新验证码后，上一轮错误次数应被清除。
        save_code_digest(redis_client, email, correct_digest)
        assert verify_code_digest(redis_client, email, wrong_digest) == "invalid"
        assert redis_client.get(error_key) == "1"

        save_code_digest(redis_client, email, correct_digest)
        assert redis_client.get(error_key) is None
        assert verify_code_digest(redis_client, email, correct_digest) == "ok"

        print("重新保存后重置错误次数验证通过")

        # ④ 多个线程提交同一个正确摘要，只允许一次成功。
        save_code_digest(redis_client, email, correct_digest)

        def submit_once(_: int) -> str:
            # _ 表示这个参数只用于配合 map，不参与业务计算。
            return verify_code_digest(redis_client, email, correct_digest)

        # max_workers=8：最多使用八个线程执行请求。
        # map：安排八次调用；list：收集全部返回结果。
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(submit_once, range(8)))

        assert results.count("ok") == 1
        assert results.count("missing") == 7

        print("并发校验仅一次成功验证通过")

    finally:
        # 不论测试成功还是报错，都清理本次测试的两个键。
        # 不清空 Redis，也不操作其他邮箱的数据。
        try:
            redis_client.delete(code_key, error_key)
        finally:
            redis_client.close()


if __name__ == "__main__":
    main()
