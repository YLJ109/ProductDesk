"""健康接口检查；--live 额外只读访问真实 PostgreSQL/Redis。"""

import argparse
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import health


class HealthTests(unittest.TestCase):
    """存活与就绪分离，依赖失败只暴露安全状态。"""

    def setUp(self):
        app = FastAPI()
        app.include_router(health.router)
        self.client = TestClient(app)

    def test_live_and_legacy_do_not_access_dependencies(self):
        with patch.object(health, "_database_ready") as database, patch.object(health, "_redis_ready") as redis:
            for path in ("/health", "/health/live"):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"status": "ok"})
                self.assertEqual(response.headers["cache-control"], "no-store")
            database.assert_not_called()
            redis.assert_not_called()

    def test_ready_success(self):
        with (
            patch.object(health, "_database_ready", return_value=True),
            patch.object(health, "_redis_ready", return_value=True),
        ):
            response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready", "checks": {"database": True, "redis": True}})

    def test_each_dependency_failure_returns_503(self):
        for database, redis in ((False, True), (True, False), (False, False)):
            with (
                patch.object(health, "_database_ready", return_value=database),
                patch.object(health, "_redis_ready", return_value=redis),
            ):
                response = self.client.get("/health/ready")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"status": "not_ready", "checks": {"database": database, "redis": redis}})
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_probe_failure_does_not_expose_exception(self):
        from psycopg import OperationalError
        from redis.exceptions import ConnectionError

        with patch.object(health.psycopg, "connect", side_effect=OperationalError("secret-database-address")):
            self.assertFalse(health._database_ready())
        with patch.object(health.Redis, "ping", side_effect=ConnectionError("secret-redis-address")):
            self.assertFalse(health._redis_ready())

    def test_database_probe_bounds_wait_and_closes_connection(self):
        with patch.object(health.psycopg, "connect") as connect:
            connection = connect.return_value.__enter__.return_value
            connection.execute.return_value.fetchone.return_value = (1,)
            self.assertTrue(health._database_ready())
        self.assertEqual(connect.call_args.kwargs["connect_timeout"], 2)
        self.assertIn("statement_timeout=1000", connect.call_args.kwargs["options"])
        connection.execute.assert_called_once_with("SELECT 1")
        connect.return_value.__exit__.assert_called_once()

    def test_redis_probe_bounds_wait_and_closes_connection(self):
        with patch.object(health, "Redis") as redis:
            client = redis.return_value.__enter__.return_value
            client.ping.return_value = True
            self.assertTrue(health._redis_ready())
        self.assertEqual(redis.call_args.kwargs["socket_connect_timeout"], 1)
        self.assertEqual(redis.call_args.kwargs["socket_timeout"], 1)
        client.ping.assert_called_once_with()
        redis.return_value.__exit__.assert_called_once()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not hasattr(health, "_database_ready"):
        raise SystemExit("请先替换 app/api/health.py；当前未验证健康检查。")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(HealthTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.live:
        # 分别执行，数据库失败不能短路并隐藏 Redis 的实际状态。
        checks = {"PostgreSQL": health._database_ready(), "Redis": health._redis_ready()}
        for name, ready in checks.items():
            print(f"真实 {name} 只读就绪检查：" + ("通过" if ready else "未就绪"), flush=True)
        if not all(checks.values()):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
