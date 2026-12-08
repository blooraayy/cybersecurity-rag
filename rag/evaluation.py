from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from .config import PROJECT_ROOT, golden_set_path, setting
from .retrieval import retrieve


CVE_IN_QUESTION = re.compile(r"\bCVE-\d{4}-\d+\b", re.I)


def _has_meaningful_filter(question: dict) -> bool:
    return any(key not in {"language"} for key in (question.get("filters") or {}))


def validate_golden_set(path: Path | None = None) -> dict:
    path = path or golden_set_path()
    questions = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    direct = [q["id"] for q in questions if CVE_IN_QUESTION.search(q.get("question", ""))]
    cross = [q["id"] for q in questions if q.get("type") == "cross_lingual"]
    filtered = [q["id"] for q in questions if _has_meaningful_filter(q)]
    language_mismatch = [
        q.get("id") for q in questions
        if q.get("expected_document_language") and q.get("language") == q.get("expected_document_language")
        and q.get("type") == "cross_lingual"
    ]
    required_cross = max(1, round(len(questions) * 0.20)) if questions else 0
    required_filtered = min(20, len(questions))
    return {
        "path": str(path),
        "question_count": len(questions),
        "cross_lingual_count": len(cross),
        "cross_lingual_ids": cross,
        "meaningfully_filtered_count": len(filtered),
        "meaningfully_filtered_ids": filtered,
        "questions_with_cve_id_in_text": direct,
        "cross_lingual_language_mismatches": language_mismatch,
        "minimums_for_final_set": {"approx_questions": 50, "cross_lingual_at_50": 10, "meaningful_filters": 20},
        "current_seed_set_meets_final_size": len(questions) >= 50,
        "current_seed_set_meets_cross_lingual_ratio": len(cross) >= required_cross,
        "current_seed_set_meets_filter_minimum": len(filtered) >= required_filtered,
        "note": "Identifier questions are allowed as a small lookup control, but should not dominate semantic retrieval evaluation. Questions 1 and 2 in the proposal seed contain CVE IDs.",
    }


def _metrics(rows: list[dict], expected: set[str]) -> dict:
    ranks = [rank for rank, row in enumerate(rows, start=1) if row["cve_id"] in expected]
    return {
        "hit": bool(ranks),
        "recall": len(set(row["cve_id"] for row in rows) & expected) / max(1, len(expected)),
        "reciprocal_rank": 1.0 / min(ranks) if ranks else 0.0,
        "retrieved_ids": [row["cve_id"] for row in rows],
        "filter_fallback": any(row.get("hnsw_filter_fallback") for row in rows),
        "underfilled": any(row.get("underfilled") for row in rows),
    }


def evaluate() -> dict:
    path = golden_set_path()
    questions = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not questions:
        raise RuntimeError(f"No questions found in {path}")
    per_question = []
    by_mode = defaultdict(list)
    for question in questions:
        row = {
            "id": question["id"],
            "type": question.get("type", "unknown"),
            "cross_lingual": question.get("type") == "cross_lingual",
            "meaningful_filter": _has_meaningful_filter(question),
            "contains_cve_identifier": bool(CVE_IN_QUESTION.search(question.get("question", ""))),
            "modes": {},
        }
        expected = set(question.get("expected_cve_ids", []))
        for mode in ("vector", "full_text", "hybrid"):
            plans = []
            results = retrieve(question["question"], mode=mode, k=10,
                               filters=question.get("filters") or {}, index_mode="exact", plans=plans)
            metrics = _metrics(results, expected)
            metrics["query_plans"] = plans
            row["modes"][mode] = metrics
            by_mode[mode].append((row, metrics))
        per_question.append(row)

    summaries = {}
    for mode, entries in by_mode.items():
        summaries[mode] = {
            "hit_rate": round(sum(m["hit"] for _, m in entries) / len(entries), 4),
            "mean_recall": round(sum(m["recall"] for _, m in entries) / len(entries), 4),
            "mrr": round(sum(m["reciprocal_rank"] for _, m in entries) / len(entries), 4),
            "cross_lingual_hit_rate": _group_hit(entries, "cross_lingual"),
            "filtered_hit_rate": _group_hit(entries, "meaningful_filter"),
            "direct_identifier_hit_rate": _group_hit(entries, "contains_cve_identifier"),
            "hnsw_filtered_underfilled_questions": sum(m["underfilled"] for q, m in entries if q["meaningful_filter"]),
            "hnsw_exact_fallback_questions": sum(m["filter_fallback"] for q, m in entries if q["meaningful_filter"]),
        }

    validation = validate_golden_set(path)
    report = {
        "question_count": len(questions),
        "golden_set_validation": validation,
        "aggregate_by_mode": summaries,
        "per_question": per_question,
        "warning": "The existing file is a six-question proposal seed set, not a frozen, manually pooled and judged final golden set. Treat these scores as a smoke measurement only.",
    }
    output = Path(setting("EVALUATION_OUTPUT", "reports/retrieval_evaluation.json"))
    if not output.is_absolute():
        output = PROJECT_ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def _group_hit(entries, key: str) -> float | None:
    selected = [(q, metrics) for q, metrics in entries if q[key]]
    if not selected:
        return None
    return round(sum(metrics["hit"] for _, metrics in selected) / len(selected), 4)
