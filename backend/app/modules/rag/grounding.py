"""证据摘录校验：不把模型自由扩写作为已核验的知识事实展示。"""

import html
import json

UNVERIFIED_ANSWER = "暂未生成可核验的回答，请查看资料原文或补充具体问题。"


def encode_sources(sources: list[dict]) -> str:
    """结构化编码可信编号与不可信正文，正文伪造的编号不能改变来源边界。"""
    return json.dumps(
        {"sources": [{"number": s["number"], "title": s.get("title", ""), "content": s["content"]} for s in sources]},
        ensure_ascii=False,
    )


def render_grounded_answer(raw: str, context: str) -> str:
    """只接受完整原文段落与当前编号；格式、归属或范围不符时整体拒绝。"""
    try:
        if len(raw) > 16000:
            return UNVERIFIED_ANSWER
        result = json.loads(raw)
        if not isinstance(result, dict) or set(result) != {"excerpts"}:
            return UNVERIFIED_ANSWER
        excerpts = result["excerpts"]
        if not isinstance(excerpts, list) or not 1 <= len(excerpts) <= 3:
            return UNVERIFIED_ANSWER
        source_data = json.loads(context)
        if not isinstance(source_data, dict) or set(source_data) != {"sources"}:
            return UNVERIFIED_ANSWER
        if not isinstance(source_data["sources"], list):
            return UNVERIFIED_ANSWER
        sources = {}
        ordered = {}
        for source in source_data["sources"]:
            if not isinstance(source, dict):
                return UNVERIFIED_ANSWER
            number, content = source.get("number"), source.get("content")
            if type(number) is not int or number < 1 or not isinstance(content, str) or number in sources:
                return UNVERIFIED_ANSWER
            ordered[number] = [line.strip() for line in content.splitlines() if line.strip()]
            sources[number] = set(ordered[number])
        rendered, seen = [], set()
        expanded = []
        for excerpt in excerpts:
            if not isinstance(excerpt, dict) or set(excerpt) != {"source", "text"}:
                return UNVERIFIED_ANSWER
            number, text = excerpt["source"], excerpt["text"]
            if type(number) is not int or not isinstance(text, str) or not 1 <= len(text) <= 800:
                return UNVERIFIED_ANSWER
            lines = text.splitlines()
            if len(lines) > 1:
                # 只拆分同一来源中完整、连续、顺序一致的正文。不得拼接、截断或抄标题。
                original = ordered.get(number, [])
                if len(lines) > 3 or any(not line or line.startswith("#") for line in lines):
                    return UNVERIFIED_ANSWER
                if not any(original[i : i + len(lines)] == lines for i in range(len(original))):
                    return UNVERIFIED_ANSWER
            else:
                lines = [text]
            expanded.extend((number, line) for line in lines)
        if len(expanded) > 3:
            return UNVERIFIED_ANSWER
        for number, text in expanded:
            # 模型摘取句中部分时，恢复其唯一的完整原文段落，保留否定和适用条件。
            matches = [line for line in sources.get(number, set()) if text == line or len(text) >= 8 and text in line]
            if len(matches) != 1 or len(matches[0]) > 800:
                return UNVERIFIED_ANSWER
            text = matches[0]
            if (number, text) in seen:
                continue
            seen.add((number, text))
            # 原文内方括号按字面显示，不能在界面上伪装成新的引用或Markdown链接。
            display = html.escape(text, quote=False).replace("\\", "\\\\").replace("[", "［").replace("]", "］")
            rendered.append(f"> {display} [{number}]")
        return "本次资料原文：\n\n" + "\n\n".join(rendered) + "\n\n未提供的细节不作推断，请结合资料适用范围核对。"
    except (ValueError, TypeError):
        return UNVERIFIED_ANSWER


def numbered_paragraphs(content: str) -> dict[str, str]:
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    return {str(i): line for i, line in enumerate(lines, 1) if len(line) <= 800 and not line.startswith("#")}


def render_agent_selection(raw: str, sources: list[dict]) -> str:
    """只从当轮已授权的正文还原段落，再复用原有引用校验。"""
    context = encode_sources(sources)
    raw = raw.strip()
    if raw.startswith("```json") and raw.endswith("```"):
        raw = raw[7:-3].strip()
    if len(raw) > 16000:
        return UNVERIFIED_ANSWER
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"excerpts"}:
            return UNVERIFIED_ANSWER
        items = data["excerpts"]
        if not isinstance(items, list) or not 1 <= len(items) <= 3:
            return UNVERIFIED_ANSWER
        paragraphs = {s["number"]: numbered_paragraphs(s["content"]) for s in sources}
        for item in items:
            if not isinstance(item, dict):
                return UNVERIFIED_ANSWER
            if set(item) == {"source", "paragraph"}:
                if type(item["source"]) is not int or type(item["paragraph"]) is not int:
                    return UNVERIFIED_ANSWER
                item["text"] = paragraphs[item["source"]][str(item.pop("paragraph"))]
        return render_grounded_answer(json.dumps(data, ensure_ascii=False), context)
    except (ValueError, KeyError, RecursionError):
        return UNVERIFIED_ANSWER


def paragraph_context(context: str) -> str:
    sources = json.loads(context)["sources"]
    return json.dumps(
        {
            "sources": [
                {"number": s["number"], "title": s.get("title", ""), "paragraphs": numbered_paragraphs(s["content"])}
                for s in sources
            ]
        },
        ensure_ascii=False,
    )


def restore_selection(raw: str, context: str) -> str:
    try:
        sources = json.loads(context)["sources"]
        return render_agent_selection(raw, sources)
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        return UNVERIFIED_ANSWER
