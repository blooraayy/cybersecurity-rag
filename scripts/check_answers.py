from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.answer import answer
from rag.config import PROJECT_ROOT, golden_set_path, setting


def main() -> None:
    path = golden_set_path()
    questions = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    results = []
    for question in questions:
        try:
            result = answer(question["question"], mode="hybrid", k=5, filters=question.get("filters") or {})
            results.append({"id": question["id"], "answer": result["answer"], "sources": result["sources"], "citation_check": result["citation_check"]})
        except Exception as exc:
            results.append({"id": question.get("id"), "error": f"{type(exc).__name__}: {exc}"})
    report = {
        "question_count": len(questions),
        "checked": sum("citation_check" in row for row in results),
        "citation_valid": sum(bool(row.get("citation_check", {}).get("valid")) for row in results),
        "results": results,
        "note": "A valid citation must identify a CVE present in the retrieved context. Human review is still needed to confirm that the cited CVE supports the specific claim.",
    }
    output = Path(setting("CITATION_REPORT", "reports/citation_checks.json"))
    if not output.is_absolute():
        output = PROJECT_ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
