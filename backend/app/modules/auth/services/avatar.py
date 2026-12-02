"""头像只保留重新编码后的像素，不保存原始文件和元数据。"""

import base64
import warnings
from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_AVATAR_BYTES = 2 * 1024 * 1024


def normalize_avatar(data: bytes) -> str:
    if not data or len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(400, "请选择不超过 2 MB 的图片")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"} or source.width * source.height > 16_000_000:
                    raise ValueError("unsupported image")
                image = ImageOps.exif_transpose(source).convert("RGB")
                image = ImageOps.fit(image, (256, 256), method=Image.Resampling.LANCZOS)
                output = BytesIO()
                image.save(output, format="JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(400, "请使用有效的 JPG、PNG 或 WebP 图片，最多 1600 万像素") from None
