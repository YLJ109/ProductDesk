from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory  # 临时目录，退出后自动清理
from time import monotonic, sleep
from zipfile import BadZipFile

import httpx
from mineru import MinerU
from mineru.exceptions import MinerUError  # SDK 的业务异常基类
from mineru.models import ExtractResult  # SDK 返回的解析结果类型

from app.core.config import get_settings
from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def parse_pdf(content: bytes, *, heartbeat: Callable[[], bool] | None = None) -> ParsedDocument:
    """通过 MinerU 解析 PDF，可在等待期间发送任务心跳。"""
    settings = get_settings()

    token = settings.mineru_api_token.get_secret_value()  # 读取配置中的密钥

    if not token.strip():
        raise DocumentParseError("未配置 MinerU 接口密钥")

    if not content or len(content) > settings.max_upload_bytes:
        raise DocumentParseError("PDF 内容为空或超过上传大小限制")

    try:
        with TemporaryDirectory(prefix="productdesk-mineru-") as directory:
            source = Path(directory) / "document.pdf"  # SDK 接收文件路径，需要保留 PDF 扩展名
            source.write_bytes(content)

            with MinerU(token=token, base_url=str(settings.mineru_api_base)) as client:
                if heartbeat is not None and not heartbeat():
                    raise DocumentParseError("当前任务执行权已失效")

                batch_id = client.submit(str(source), model="vlm")  # SDK 上传文件并提交解析
                result = wait_for_parse_result(client, batch_id, heartbeat=heartbeat)  # 等待时更新心跳

            if result.state != "done":
                raise DocumentParseError("MinerU 未能完成 PDF 解析")

            text = result.markdown  # SDK 返回的 Markdown 正文
            if not isinstance(text, str) or not text.strip():
                raise DocumentParseError("PDF 没有可解析的正文")

    except (MinerUError, httpx.HTTPError, OSError, ValueError, BadZipFile):
        raise DocumentParseError("PDF 解析失败，请检查文件或稍后重试") from None

    return ParsedDocument(
        parser_version="mineru-vlm-v1",  # 项目适配版本，后续转换规则变化时递增
        blocks=[ParsedBlock(text=text)],  # 先保留整篇正文，不虚构页码
    )


def wait_for_parse_result(
    client: MinerU, batch_id: str, *, heartbeat: Callable[[], bool] | None = None
) -> ExtractResult:
    """轮询单文件解析结果，可在查询时更新任务心跳。"""
    settings = get_settings()
    deadline = monotonic() + settings.mineru_max_wait_seconds  # 等待截止时间，不受系统时间调整影响

    while True:
        if monotonic() >= deadline:
            raise DocumentParseError("等待 MinerU 解析结果超时")

        if heartbeat is not None and not heartbeat():
            raise DocumentParseError("当前任务执行权已失效")

        results = client.get_batch(batch_id)  # SDK 查询状态，完成时自动下载解析结果

        if monotonic() >= deadline:
            raise DocumentParseError("等待 MinerU 解析结果超时")

        if len(results) > 1:
            raise DocumentParseError("MinerU 返回的文件数量异常")

        if results:
            result = results[0]  # 当前项目每个批次只提交一个文件

            if result.state == "failed":
                raise DocumentParseError("MinerU 未能完成 PDF 解析")

            if result.state == "done":
                if heartbeat is not None and not heartbeat():
                    raise DocumentParseError("当前任务执行权已失效")
                return result

        remaining = deadline - monotonic()  # 还允许等待多少秒
        if remaining > 0:
            sleep(min(settings.mineru_poll_interval_seconds, remaining))
