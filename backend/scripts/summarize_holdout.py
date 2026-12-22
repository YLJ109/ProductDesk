import json
import math
import statistics
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from scripts.live_holdout import (
    UNVERIFIED_ANSWER,
    ParsedBlock,
    ParsedDocument,
    encode_sources,
    restore_selection,
    split_parent_child_document,
)


def summarize(path):
    data = json.loads(Path("evals/after-sales-v6.json").read_text("utf8"))
    docs = {}
    for d in data["documents"]:
        if d["workspace"] != "allowed" or not d["published"]:
            continue
        parents, _ = split_parent_child_document(
            ParsedDocument(parser_version="evaluation-v1", blocks=[ParsedBlock(text=d["text"])]),
            content_format="text",
            parent_chunk_size=3000,
            chunk_size=1000,
            chunk_overlap=150,
            version_id=uuid5(NAMESPACE_URL, data["version"] + d["id"]),
        )
        assert len(parents) == 1
        docs[d["id"]] = parents[0].page_content
    rows = json.loads(path.read_text("utf8"))["samples"]
    ids = [x["id"] for x in data["cases"] if x["split"] == "holdout"]
    assert [r["id"] for r in rows] == ids[: len(rows)]
    for r in rows:
        context = encode_sources([{"number": n, "content": docs[k]} for n, k in enumerate(r["found"], 1)])
        r["replay"] = bool(r["found"]) and restore_selection(r["raw_answer"], context) != UNVERIFIED_ANSWER
    report = {"completed": len(rows), "expected": len(ids), "status_ok": sum(r["status"] == "completed" for r in rows)}
    for kind in ("ms", "retrieval", "total_ms"):
        samples = sorted(r[kind] for r in rows)
        report[kind] = [round(statistics.median(samples), 2), samples[math.ceil(0.95 * len(samples)) - 1]]
    for answerable in (True, False):
        group = [r for r in rows if r["answerable"] == answerable]
        report[str(answerable)] = {
            "count": len(group),
            "before": sum(r["grounding_accepted"] for r in group),
            "after": sum(r["replay"] for r in group),
        }
    for key in ["input_tokens", "output_tokens"]:
        report[key] = sum(u[key] for r in rows for u in r["usage"])
    report["estimate_cny_non_thinking"] = (0.8 * report["input_tokens"] + 2 * report["output_tokens"]) / 1000000
    print(json.dumps(report))


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
