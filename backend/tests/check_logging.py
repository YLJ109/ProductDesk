"""日志纯本地验证，不连接数据库、Redis 或邮件服务。"""

import io
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.core.config import get_settings
from app.core.logging import configure_logging, request_id


def main() -> None:
    root = logging.getLogger()
    previous, level = root.handlers[:], root.level
    # 保存现有处理器，避免 basicConfig(force=True) 关闭测试外部的处理器。
    root.handlers = []
    try:
        with TemporaryDirectory() as temp:
            settings = get_settings().model_copy(
                update={"log_to_file": True, "log_directory": Path(temp), "log_max_bytes": 1024, "log_backup_count": 2}
            )
            output = io.StringIO()
            with patch("app.core.logging.get_settings", return_value=settings), patch("sys.stderr", output):
                configure_logging("test")
                configure_logging("test")
                assert len(root.handlers) == 2
                token = request_id.set("test-request")
                try:
                    logger = logging.getLogger("app.test")
                    logger.info("token=private-token redis://user:private-password@localhost/1")
                    try:
                        raise ValueError("password=private-value")
                    except ValueError:
                        logger.exception("test failure")
                finally:
                    request_id.reset(token)
                data = output.getvalue()
                assert "test-request" in data and "Traceback" in data
                assert all(secret not in data for secret in ("private-token", "private-password", "private-value"))
                assert "[REDACTED]" in data
                for _ in range(50):
                    logger.info("rotation %s", "x" * 100)
                assert 1 <= len(list(Path(temp).glob("test-*.log*"))) <= 3
                print("PASS: request context, traceback, redaction, repeated setup and file rotation")
            for handler in root.handlers[:]:
                handler.close()
                root.removeHandler(handler)
    finally:
        for handler in root.handlers[:]:
            handler.close()
            root.removeHandler(handler)
        root.handlers = previous
        root.setLevel(level)


if __name__ == "__main__":
    main()
