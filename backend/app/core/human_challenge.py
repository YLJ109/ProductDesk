"""生成自建滑块拼图。只产生图像和答案，不判断用户身份，不操作 Redis。"""

from base64 import b64encode
from io import BytesIO
from random import SystemRandom

from PIL import Image, ImageChops, ImageDraw, ImageFilter

IMAGE_WIDTH = 320
IMAGE_HEIGHT = 160
PIECE_WIDTH = 52
_random = SystemRandom()


def _png_data(image: Image.Image) -> str:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + b64encode(buffer.getvalue()).decode("ascii")


def create_puzzle() -> tuple[dict, int]:
    """返回公开图像字段与私有目标横坐标；答案只交给服务端保存。"""
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT))
    draw = ImageDraw.Draw(image)
    colors = _random.choice(
        [
            ((180, 212, 243), (58, 112, 163), (36, 77, 115)),
            ((187, 221, 211), (66, 133, 124), (29, 89, 90)),
            ((224, 205, 226), (132, 124, 173), (78, 83, 135)),
        ]
    )
    for y in range(IMAGE_HEIGHT):
        fraction = y / IMAGE_HEIGHT
        draw.line((0, y, IMAGE_WIDTH, y), fill=tuple(int(c * (1 - fraction * 0.2)) for c in colors[0]))
    sun_x, sun_y = _random.randint(25, 285), _random.randint(18, 52)
    draw.ellipse((sun_x - 15, sun_y - 15, sun_x + 15, sun_y + 15), fill=(247, 236, 208))
    for layer, color in enumerate(colors[1:]):
        points = [(-20, IMAGE_HEIGHT)]
        points += [(x, _random.randint(42 + layer * 30, 100 + layer * 25)) for x in range(-20, IMAGE_WIDTH + 40, 32)]
        points.append((IMAGE_WIDTH + 20, IMAGE_HEIGHT))
        draw.polygon(points, fill=color)
    # 每次不同的纹理让切片与背景可对齐，不返回整张未挖孔原图。
    for _ in range(95):
        x, y = _random.randrange(IMAGE_WIDTH), _random.randrange(IMAGE_HEIGHT)
        draw.line((x, y, x + _random.randint(3, 15), y + _random.randint(-8, 8)), fill=_random.choice(colors), width=1)

    target_x = _random.randint(90, IMAGE_WIDTH - PIECE_WIDTH - 15)
    top = _random.randint(25, IMAGE_HEIGHT - PIECE_WIDTH - 12)
    mask = Image.new("L", (PIECE_WIDTH, PIECE_WIDTH), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle((5, 10, 43, 48), radius=4, fill=255)
    mask_draw.ellipse((17, 0, 31, 16), fill=255)
    mask_draw.ellipse((35, 22, 51, 36), fill=255)
    mask_draw.ellipse((-3, 22, 13, 36), fill=0)
    piece = image.crop((target_x, top, target_x + PIECE_WIDTH, top + PIECE_WIDTH)).convert("RGBA")
    piece.putalpha(mask)
    # 深色缺口和浅色边缘用于视觉对齐；目标坐标不进入公开 JSON。
    hole = image.crop((target_x, top, target_x + PIECE_WIDTH, top + PIECE_WIDTH)).point(lambda c: int(c * 0.36))
    image.paste(hole, (target_x, top), mask)
    edge = mask.filter(ImageFilter.MaxFilter(3))
    edge_draw = Image.new("RGB", (PIECE_WIDTH, PIECE_WIDTH), (235, 244, 255))
    # 边缘只覆盖 mask 外的一圈，不破坏切片内容。
    image.paste(edge_draw, (target_x, top), ImageChops.subtract(edge, mask))
    return {
        "background_image": _png_data(image),
        "piece_image": _png_data(piece),
        "image_width": IMAGE_WIDTH,
        "image_height": IMAGE_HEIGHT,
        "piece_width": PIECE_WIDTH,
        "piece_top": top,
    }, target_x
