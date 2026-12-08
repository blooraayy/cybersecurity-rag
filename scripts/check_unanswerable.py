from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.config import PROJECT_ROOT, setting
from rag.retrieval import retrieve


FIELDS = ("query_id", "query", "query_language")


def main() -> None:
    configured = Path(setting("LAB10_UNANSWERABLE", "data/golden_set/unanswerable.csv"))
    path = configured if configured.is_absolute() else PROJECT_ROOT / configured
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError(f"unanswerable.csv must have columns {', '.join(FIELDS)}")
        questions = list(reader)
    if len(questions) != 5 or {row["query_id"] for row in questions} != {f"U{i}" for i in range(1, 6)}:
        raise ValueError("unanswerable.csv must contain exactly U1 through U5.")

    results = []
    for question in questions:
        if question["query_language"].strip().casefold() not in {"en", "es"}:
            raise ValueError(f"{question['query_id']} query_language must be en or es.")
        for mode in ("vector", "full_text", "hybrid"):
            hits = retrieve(question["query"], mode=mode, k=5, index_mode="exact")
            results.append({
                "query_id": question["query_id"], "query": question["query"],
                "query_language": question["query_language"], "mode": mode,
                "top_results": [{
                    "doc_id": hit["cve_id"], "title": hit.get("title"),
                    "language": hit["language"], "chunk": hit.get("content"),
                } for hit in hits],
                "manual_review": "",
            })

    report_path = PROJECT_ROOT / "reports" / "lab10_unanswerable_checks.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "manual_review_complete": False,
        "instruction": "Read the shown document text and decide manually whether each top result answers the question. Retrieval scores are not relevance labels. Use manual_review=no only after confirming that the result does not answer the question, then set manual_review_complete to true.",
        "results": results,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved top results for manual abstention review to {report_path}.")


if __name__ == "__main__":
    main()
