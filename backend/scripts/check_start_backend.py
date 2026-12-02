"""启动入口检查：不启动 API、Worker 或前端。"""

import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import start_backend as launcher


class LauncherTests(unittest.TestCase):
    def test_backend_keeps_four_services(self):
        commands = launcher.service_commands(Path("python.exe"))
        self.assertEqual([name for name, _, _ in commands], ["API", "Worker", "Maintenance", "Beat"])
        self.assertTrue(all(directory == launcher.BACKEND for _, _, directory in commands))

    def test_frontend_uses_direct_node_and_fixed_port(self):
        with patch.object(launcher.shutil, "which", return_value="node.exe"):
            with patch.object(Path, "is_file", return_value=True):
                commands = launcher.service_commands(Path("python.exe"), frontend=True)
        name, command, directory = commands[-1]
        self.assertEqual(name, "Frontend")
        self.assertEqual(command[0], "node.exe")
        self.assertEqual(command[-3:], ["--port", "5173", "--strictPort"])
        self.assertEqual(directory, launcher.BACKEND.parent / "frontend")

    def test_managed_api_has_no_reload_supervisor(self):
        from scripts import serve_api

        commands = launcher.service_commands(Path("python.exe"))
        self.assertIn("scripts.serve_api", commands[0][1])
        with patch.object(serve_api.uvicorn, "run") as run:
            serve_api.main()
            self.assertIs(run.call_args.kwargs["reload"], False)
            self.assertEqual(run.call_args.kwargs["loop"], "asyncio:SelectorEventLoop")

    def test_missing_node_stops_before_start(self):
        with patch.object(launcher.shutil, "which", return_value=None):
            with self.assertRaises(SystemExit):
                launcher.service_commands(Path("python.exe"), frontend=True)

    def test_occupied_port_is_rejected(self):
        with patch.object(launcher.socket, "socket") as socket:
            socket.return_value.__enter__.return_value.connect_ex.return_value = 0
            with self.assertRaisesRegex(SystemExit, "8000"):
                launcher.check_ports(True)

    def test_missing_infrastructure_does_not_start_docker(self):
        with patch.object(launcher.socket, "create_connection", side_effect=OSError):
            with patch.object(launcher.subprocess, "run") as command:
                with self.assertRaisesRegex(SystemExit, "基础服务未就绪"):
                    launcher.infrastructure()
                command.assert_not_called()

    def test_docker_not_running_stops_before_container_commands(self):
        with patch.object(launcher.subprocess, "run") as command:
            command.return_value.returncode = 1
            with self.assertRaisesRegex(SystemExit, "Docker 引擎未运行"):
                launcher.infrastructure(docker=True)
            self.assertEqual(command.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
