"""精简环境配置边界，不访问外部服务或输出凭据。"""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.config import Settings


class SettingsBoundaryTests(unittest.TestCase):
    """固定策略随代码发布，部署连接仍可覆盖。"""

    def test_environment_cannot_override_fixed_policy(self):
        with patch.dict(
            os.environ,
            {"MAX_UPLOAD_BYTES": "1", "SESSION_TTL_SECONDS": "1800", "CHAT_INPUT_MAX_CHARS": "3000", "DB_PORT": "5544"},
        ):
            settings = Settings()
        self.assertEqual(settings.max_upload_bytes, 20971520)
        self.assertEqual(settings.session_ttl_seconds, 1800)
        self.assertEqual(settings.chat_input_max_chars, 3000)
        self.assertEqual(settings.db_port, 5544)

    def test_env_files_contain_only_deployment_fields(self):
        root = Path(__file__).resolve().parents[2]
        compose_fields = {"SITE_ADDRESS", "BIND_ADDRESS", "HTTP_PORT", "HTTPS_PORT", "IMAGE_TAG"}
        for relative in ("backend/.env", "backend/.env.example", "deploy/app/.env", "deploy/app/.env.example"):
            names = []
            for line in (root / relative).read_text(encoding="utf-8").splitlines():
                if not line.strip() or line.startswith("#"):
                    continue
                name = line.split("=", 1)[0].strip()
                self.assertTrue(name.lower() in Settings.environment_fields or name in compose_fields, name)
                names.append(name)
            self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
