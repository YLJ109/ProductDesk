"""通过 MinerU SDK 将 PDF 解析为 Markdown。"""

from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from zipfile import BadZipFile

import httpx
from mineru import MinerU
from mineru.exceptions import MinerUError

from app.core.config import get_settings
from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def parse_pdf(content: bytes, *, heartbeat: Callable[[], bool] | None = None) -> ParsedDocument:
    """解析 PDF；heartbeat 用于通知后台任务仍在运行。"""
    settings = get_settings()
    token = settings.mineru_api_token.get_secret_value()

    if not token.strip():
        raise DocumentParseError("未配置 MinerU 接口密钥")
    if not content or len(content) > settings.max_upload_bytes:
        raise DocumentParseError("PDF 内容为空或超过上传大小限制")

    try:
        with TemporaryDirectory(prefix="productdesk-mineru-") as directory:
            source = Path(directory) / "document.pdf"
            source.write_bytes(content)  # SDK 接收文件路径，临时文件退出时自动清理

            with MinerU(token=token, base_url=str(settings.mineru_api_base)) as client:
                if heartbeat is not None and not heartbeat():
                    raise DocumentParseError("当前任务执行权已失效")

                batch_id = client.submit(str(source), model="vlm")
                deadline = monotonic() + settings.mineru_max_wait_seconds

                while True:
                    if monotonic() >= deadline:
                        raise DocumentParseError("等待 MinerU 解析结果超时")
                    if heartbeat is not None and not heartbeat():
                        raise DocumentParseError("当前任务执行权已失效")

                    results = client.get_batch(batch_id)  # 完成后 SDK 自动下载并解压结果

                    if monotonic() >= deadline:
                        raise DocumentParseError("等待 MinerU 解析结果超时")
                    if len(results) > 1:
                        raise DocumentParseError("MinerU 返回的文件数量异常")

                    if results:
                        result = results[0]
                        if result.state == "failed":
                            raise DocumentParseError("MinerU 未能完成 PDF 解析")
                        if result.state == "done":
                            if heartbeat is not None and not heartbeat():
                                raise DocumentParseError("当前任务执行权已失效")
                            text = result.markdown
                            break

                    remaining = deadline - monotonic()
                    sleep(max(0, min(settings.mineru_poll_interval_seconds, remaining)))

    except (MinerUError, httpx.HTTPError, OSError, ValueError, BadZipFile) as exc:
        raise DocumentParseError("PDF 解析失败，请检查文件或稍后重试") from exc

    if not isinstance(text, str) or not text.strip():
        raise DocumentParseError("PDF 没有可解析的正文")

    return ParsedDocument(
        parser_version="mineru-vlm-v1",
        blocks=[ParsedBlock(text=text)],
    )