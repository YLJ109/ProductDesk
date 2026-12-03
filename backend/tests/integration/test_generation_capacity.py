"""真实Redis原子限额；只清理本轮随机前缀。"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app.core.redis_client import redis_client
from app.modules.conversations.admission import ACQUIRE, RELEASE

pytestmark = pytest.mark.integration


@pytest.fixture
def keys():
    prefix = "productdesk:test:capacity:" + uuid4().hex
    keys = [prefix + ":user", prefix + ":workspace"]
    try:
        yield keys
    finally:
        found = list(redis_client.scan_iter(match=prefix + "*"))
        if found:
            redis_client.delete(*found)


def reserve(keys, token, user=2, workspace=3, rate=100, daily=100):
    return redis_client.eval(ACQUIRE, 2, *keys, token, user, workspace, rate, rate, daily, 10)


def test_concurrent_reservations_never_exceed_limit(keys):
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: reserve(keys, str(i)), range(16)))
    assert results.count(0) == 2
    assert results.count(1) == 14
    assert [redis_client.zcard(key) for key in keys] == [2, 2]
    for i, result in enumerate(results):
        if result == 0:
            redis_client.eval(RELEASE, 2, *keys, str(i))
            redis_client.eval(RELEASE, 2, *keys, str(i))
    assert [redis_client.zcard(key) for key in keys] == [0, 0]


@pytest.mark.parametrize("rate,daily,expected", [(1, 100, 2), (100, 1, 3)])
def test_release_does_not_reset_rate_or_daily_quota(keys, rate, daily, expected):
    assert reserve(keys, "first", rate=rate, daily=daily) == 0
    redis_client.eval(RELEASE, 2, *keys, "first")
    assert reserve(keys, "second", rate=rate, daily=daily) == expected
    assert [redis_client.zcard(key) for key in keys] == [0, 0]


def test_workspace_limit_does_not_partially_reserve_user(keys):
    assert reserve(keys, "first", workspace=1) == 0
    other = [keys[0] + ":other", keys[1]]
    assert reserve(other, "second", workspace=1) == 1
    assert redis_client.zcard(other[0]) == 0
