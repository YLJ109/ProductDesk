"""读取版本化提示词目录；正文不散落业务代码，不执行模板代码。"""

import tomllib
from functools import lru_cache
from pathlib import Path

PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts.toml"


@lru_cache(maxsize=1)
def _catalog() -> dict:
    """一次启动固定一份提示词，缺失或空文本立即拒绝加载。"""
    with PROMPT_FILE.open("rb") as source:
        data = tomllib.load(source)
    if not isinstance(data.get("version"), str) or not data["version"].strip():
        raise ValueError("提示词目录缺少版本")
    prompts = data.get("prompts")
    if (
        not isinstance(prompts, dict)
        or not prompts
        or any(not isinstance(value, str) or not value.strip() for value in prompts.values())
    ):
        raise ValueError("提示词目录包含空值或无效文本")
    return data


def get_prompt(name: str) -> str:
    """仅按固定名称读取；变量由现有 LangChain 消息模板绑定。"""
    return _catalog()["prompts"][name].strip()


def prompt_version() -> str:
    """返回当前进程加载的提示词版本，供验收与故障定位。"""
    return _catalog()["version"]
