"""检查 Beat 失效 PID 处理；仅操作临时目录。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import start_backend as launcher


class InfrastructureTests(unittest.TestCase):
    def test_only_start_project_containers(self):
        from subprocess import CompletedProcess
        from types import SimpleNamespace

        settings = SimpleNamespace(
            db_host="127.0.0.1",
            db_port=5432,
            redis_host="127.0.0.1",
            redis_port=6380,
            celery_broker_url=SimpleNamespace(get_secret_value=lambda: "redis://localhost:6380/1"),
            milvus_uri="http://localhost:19530",
        )
        started = []

        def docker(command, **kwargs):
            output = ""
            if command[1] == "ps":
                output = "other-redis\nproductdesk-redis\nproductdesk-p8-redis-1\n"
            elif command[1] == "inspect":
                output = '{"6379/tcp":[{"HostPort":"6380"}]}'
            elif command[1] == "start":
                started.append(command[2])
            return CompletedProcess(command, 0, stdout=output)

        with (
            patch("app.core.config.get_settings", return_value=settings),
            patch.object(launcher.subprocess, "run", side_effect=docker),
            patch.object(launcher.socket, "create_connection"),
        ):
            launcher.infrastructure(docker=True)
        self.assertEqual(started, ["productdesk-redis"])


class BeatPidTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / "runtime").mkdir()
        self.pidfile = root / "runtime" / "celerybeat.pid"
        target = patch.object(launcher, "BACKEND", root)
        target.start()
        self.addCleanup(target.stop)

    def test_absent_file(self):
        launcher.check_beat_pid(True)

    def test_preview_keeps_stale_file(self):
        self.pidfile.write_text("5180\n", encoding="utf-8")
        with patch.object(launcher, "process_exists", return_value=False):
            launcher.check_beat_pid()
        self.assertTrue(self.pidfile.exists())

    def test_removes_confirmed_stale_file(self):
        self.pidfile.write_text("5180\n", encoding="utf-8")
        with patch.object(launcher, "process_exists", return_value=False):
            launcher.check_beat_pid(True)
        self.assertFalse(self.pidfile.exists())

    def test_keeps_live_process_file(self):
        self.pidfile.write_text("5180\n", encoding="utf-8")
        with patch.object(launcher, "process_exists", return_value=True):
            with self.assertRaises(SystemExit):
                launcher.check_beat_pid(True)
        self.assertTrue(self.pidfile.exists())

    def test_invalid_pid_is_not_deleted(self):
        for content in ("", "wrong", "0", "-1"):
            self.pidfile.write_text(content, encoding="utf-8")
            with self.assertRaises(SystemExit):
                launcher.check_beat_pid(True)
            self.assertTrue(self.pidfile.exists())

    def test_changed_file_is_not_deleted(self):
        self.pidfile.write_text("5180\n", encoding="utf-8")

        def process_changed(pid):
            self.pidfile.write_text("9999\n", encoding="utf-8")
            return False

        with patch.object(launcher, "process_exists", side_effect=process_changed):
            with self.assertRaises(SystemExit):
                launcher.check_beat_pid(True)
        self.assertEqual(self.pidfile.read_text(encoding="utf-8"), "9999\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
