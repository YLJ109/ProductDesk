"""项目路径工具，不依赖配置、数据库或终端当前目录。"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # productdesk 项目根目录


def resolve_project_path(path: Path) -> Path:
    """相对路径以项目根目录为起点，完整绝对路径保持原有位置。"""
    path = path.expanduser()  # 支持 ~ 表示用户目录
    if path.is_absolute():
        return path.resolve()
    if path.drive or path.root:
        raise ValueError("请使用 backend/storage 这样的相对路径，或包含盘符的完整绝对路径")
    return (PROJECT_ROOT / path).resolve()
