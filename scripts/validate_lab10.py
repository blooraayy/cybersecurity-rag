from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.config import PROJECT_ROOT, setting


QUESTION_FIELDS = ("query_id", "query", "query_language", "cross_lingual", "filters", "source_doc")
UNANSWERABLE_FIELDS = ("query_id", "query", "query_language")
POOL_FIELDS = ("query_id", "query", "doc_id", "title", "language", "best_chunk", "relevant")
JUDGMENT_FIELDS = ("query_id", "doc_id", "relevant")
ALLOWED_FILTERS = {
    "language", "cve_year", "affected_platforms", "affected_vendors",
    "vulnerability_types", "affected_system_contains",
}
CVE_ID_RE = re.compile("CVE-[0-9]{4}-[0-9]+", re.I)


def _path(env_name: str, default: str) -> Path:
    configured = Path(setting(env_name, default))
    return configured if configured.is_absolute() else PROJECT_ROOT / configured


def _read_csv(path: Path, fields: tuple[str, ...]) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required file not found: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError(f"{path} must have columns: {', '.join(fields)}")
        return list(reader)


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _filters(value: str) -> dict:
    filters = json.loads(value) if value.strip() else {}
    if not isinstance(filters, dict):
        raise ValueError("filters must be a JSON object.")
    unknown = set(filters) - ALLOWED_FILTERS
    if unknown:
        raise ValueError(f"Unsupported filters: {sorted(unknown)}.")
    return filters


def _export_judgments(pool_rows: list[dict[str, str]], destination: Path) -> None:
    merged = {}
    if destination.exists():
        for row in _read_csv(destination, JUDGMENT_FIELDS):
            pair = (row["query_id"], row["doc_id"])
            if row["relevant"] not in {"0", "1"}:
                raise ValueError(f"Existing judgments.csv has invalid value for {pair}.")
            merged[pair] = row

    for row in pool_rows:
        relevance = row["relevant"].strip()
        if relevance in {"0", "1"}:
            merged[(row["query_id"], row["doc_id"])] = {
                "query_id": row["query_id"], "doc_id": row["doc_id"], "relevant": relevance,
            }
    _write_csv(destination, JUDGMENT_FIELDS, list(merged.values()))


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Lab 10 CSVs and write their composition summary.")
    parser.add_argument("--without-db", action="store_true",
                        help="Check CSV structure and counts without verifying document IDs or filters in PostgreSQL.")
    parser.add_argument("--export-judgments", action="store_true",
                        help="Merge explicit 0/1 labels from pool_to_judge.csv into judgments.csv.")
    args = parser.parse_args()

    question_path = _path("LAB10_QUESTIONS", "data/golden_set/questions.csv")
    unanswerable_path = _path("LAB10_UNANSWERABLE", "data/golden_set/unanswerable.csv")
    pool_path = _path("LAB10_POOL_TO_JUDGE", "data/golden_set/pool_to_judge.csv")
    judgments_path = _path("LAB10_JUDGMENTS", "data/golden_set/judgments.csv")
    criterion_path = _path("LAB10_RELEVANCE_CRITERION", "data/golden_set/relevance_criterion.txt")
    output_path = _path("LAB10_SUMMARY", "reports/lab10_composition.json")
    errors = []
    warnings = []

    try:
        questions = _read_csv(question_path, QUESTION_FIELDS)
        unanswerable = _read_csv(unanswerable_path, UNANSWERABLE_FIELDS)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Lab 10 CSV check failed: {exc}")
        return 1

    try:
        pool_rows = _read_csv(pool_path, POOL_FIELDS)
    except FileNotFoundError:
        pool_rows = []
        warnings.append("pool_to_judge.csv has not been generated.")
    except ValueError as exc:
        pool_rows = []
        errors.append(str(exc))

    if args.export_judgments:
        _export_judgments(pool_rows, judgments_path)
    try:
        judgments = _read_csv(judgments_path, JUDGMENT_FIELDS)
    except FileNotFoundError:
        judgments = []
        warnings.append("judgments.csv is missing. Export it after manual judgments are complete.")
    except ValueError as exc:
        judgments = []
        errors.append(str(exc))

    question_by_id = {}
    for row in questions:
        query_id = row["query_id"].strip()
        if not query_id.isdecimal() or int(query_id) < 1 or query_id in question_by_id:
            errors.append(f"Question ID is empty or duplicated: {query_id!r}.")
            continue
        if not row["query"].strip():
            errors.append(f"Question {query_id} is empty.")
        if not CVE_ID_RE.fullmatch(row["source_doc"].strip()):
            errors.append(f"Question {query_id} needs a stable CVE source_doc identifier.")
        if CVE_ID_RE.search(row["query"]):
            errors.append(f"Question {query_id} contains a CVE identifier.")
        if row["query_language"].strip().casefold() not in {"en", "es"}:
            errors.append(f"Question {query_id} has unsupported language.")
        if row["cross_lingual"].strip() not in {"0", "1"}:
            errors.append(f"Question {query_id} cross_lingual must be 0 or 1.")
        try:
            filters = _filters(row["filters"])
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"Question {query_id} has invalid filters: {exc}")
            filters = {}
        if row["cross_lingual"].strip() == "1" and "language" in filters:
            errors.append(f"Cross-lingual question {query_id} must not use a language filter.")
        question_by_id[query_id] = {**row, "filters_parsed": filters}

    cross_ids = [
        query_id for query_id, question in question_by_id.items()
        if question["cross_lingual"].strip() == "1"
    ]
    filtered_ids = [
        query_id for query_id, question in question_by_id.items()
        if any(key != "language" for key in question["filters_parsed"])
    ]
    filter_signatures = {
        json.dumps(question_by_id[query_id]["filters_parsed"], sort_keys=True, ensure_ascii=False)
        for query_id in filtered_ids
    }
    filter_fields = sorted({
        key for query_id in filtered_ids
        for key in question_by_id[query_id]["filters_parsed"] if key != "language"
    })
    if len(filtered_ids) >= 20 and len(filter_signatures) < 2:
        warnings.append("All filtered questions use the same filter. Vary filter fields or selectivity.")
    if len(questions) < 50:
        warnings.append(f"Question set has {len(questions)} questions. Lab 10 asks for about 50.")
    required_cross = math.ceil(len(questions) * 0.20)
    if len(cross_ids) < required_cross:
        errors.append(f"Need at least {required_cross} cross-lingual questions; found {len(cross_ids)}.")
    if len(filtered_ids) < 20:
        errors.append(f"Need at least 20 questions with a non-language filter; found {len(filtered_ids)}.")
    if len(unanswerable) != 5 or {row["query_id"] for row in unanswerable} != {f"U{i}" for i in range(1, 6)}:
        errors.append("unanswerable.csv must contain exactly U1 through U5.")
    for row in unanswerable:
        if not row["query"].strip() or row["query_language"].strip().casefold() not in {"en", "es"}:
            errors.append(f"{row['query_id']} needs question text and language en or es.")
    if not criterion_path.is_file() or not criterion_path.read_text(encoding="utf-8").strip():
        errors.append("Write the relevance criterion in relevance_criterion.txt before judging.")

    if args.export_judgments:
        try:
            judgments = _read_csv(judgments_path, JUDGMENT_FIELDS)
        except (FileNotFoundError, ValueError) as exc:
            errors.append(str(exc))
            judgments = []

    pool_pairs = set()
    pool_relevance = {}
    for row in pool_rows:
        pair = (row["query_id"], row["doc_id"])
        if pair in pool_pairs:
            errors.append(f"Duplicate pool pair {pair}.")
        pool_pairs.add(pair)
        pool_relevance[pair] = row["relevant"].strip()
        if row["relevant"].strip() not in {"0", "1"}:
            errors.append(f"Pool pair {pair} still needs a manual 0 or 1.")
        if row["query_id"] not in question_by_id:
            errors.append(f"Pool pair references unknown query_id {row['query_id']}.")

    pairs = set()
    relevant_by_question = Counter()
    judgments_by_question = Counter()
    for row in judgments:
        pair = (row["query_id"], row["doc_id"])
        if pair in pairs:
            errors.append(f"Duplicate judgment pair {pair}.")
        pairs.add(pair)
        if pool_rows and pair not in pool_pairs:
            errors.append(f"Judgment pair {pair} is not in the pool.")
        if row["query_id"] not in question_by_id:
            errors.append(f"Judgment references unknown query_id {row['query_id']}.")
        if not CVE_ID_RE.fullmatch(row["doc_id"].strip()):
            errors.append(f"Judgment {pair} must use a stable CVE document identifier.")
        if row["relevant"] not in {"0", "1"}:
            errors.append(f"Judgment {pair} must have relevance 0 or 1.")
            continue
        judgments_by_question[row["query_id"]] += 1
        relevant_by_question[row["query_id"]] += row["relevant"] == "1"

    source_ids = {
        query_id: row["source_doc"].strip()
        for query_id, row in question_by_id.items()
    }
    for pair, relevance in pool_relevance.items():
        if relevance in {"0", "1"} and pair in pairs and judgments:
            judgment = next(
                row for row in judgments
                if row["query_id"] == pair[0] and row["doc_id"] == pair[1]
            )
            if judgment["relevant"] != relevance:
                errors.append(f"Pool and judgments.csv disagree for {pair}.")
    for query_id in question_by_id:
        if judgments_by_question[query_id] == 0:
            errors.append(f"Question {query_id} has no relevance judgments.")
        if (query_id, source_ids[query_id]) not in pairs:
            errors.append(f"Source document for {query_id} is missing from judgments.csv.")
        else:
            source_row = next(row for row in judgments
                              if row["query_id"] == query_id and row["doc_id"] == source_ids[query_id])
            if source_row["relevant"] != "1":
                errors.append(f"Source document for {query_id} must be marked relevant.")

    unanswerable_checks_path = PROJECT_ROOT / "reports" / "lab10_unanswerable_checks.json"
    if not unanswerable_checks_path.is_file():
        warnings.append("Run check_unanswerable.py and manually review its top results.")
    else:
        check_data = json.loads(unanswerable_checks_path.read_text(encoding="utf-8"))
        if not check_data.get("manual_review_complete"):
            warnings.append("Unanswerable search results still need manual review.")
        elif any(row.get("manual_review") != "no" for row in check_data.get("results", [])):
            errors.append("Each top result for U1–U5 must be manually confirmed as not answering the question.")
        elif len(check_data.get("results", [])) != 15:
            errors.append("The unanswerable review must contain 5 questions in all 3 retrieval modes.")

    database_summary = {"status": "not checked"}
    if not args.without_db:
        try:
            from rag.db import connect
            from rag.retrieval import _filters as build_filter

            with connect() as conn:
                missing_ids = sorted({
                    row["doc_id"] for row in judgments + pool_rows
                    if row["doc_id"]
                } | set(source_ids.values()))
                if missing_ids:
                    known = {row[0] for row in conn.execute(
                        "SELECT cve_id FROM documents WHERE cve_id = ANY(%s)", (missing_ids,)
                    )}
                    unknown = sorted(set(missing_ids) - known)
                    if unknown:
                        errors.append(f"Unknown stable document IDs: {', '.join(unknown[:20])}")
                selectivity = {}
                for query_id, question in question_by_id.items():
                    filters = question["filters_parsed"]
                    filter_sql, params = build_filter(filters)
                    source_match = conn.execute(
                        f"SELECT language FROM documents d WHERE d.cve_id = %s AND {filter_sql}",
                        (source_ids[query_id], *params),
                    ).fetchone()
                    if source_match is None:
                        errors.append(f"Source for {query_id} is missing or fails its metadata filter.")
                    elif question["cross_lingual"].strip() == "1" and source_match[0] == question["query_language"].strip().casefold():
                        errors.append(f"Cross-lingual source for {query_id} has the query language.")
                    if filters:
                        count = conn.execute(
                            f"SELECT count(*) FROM documents d WHERE {filter_sql}", params
                        ).fetchone()[0]
                        total = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
                        fraction = count / max(1, total)
                        selectivity[query_id] = {
                            "matching_documents": count, "corpus_documents": total,
                            "fraction": fraction,
                        }
                        if fraction <= 0.01 or fraction >= 0.95:
                            warnings.append(
                                f"Review filter selectivity for {query_id}: it matches {fraction:.1%} of documents."
                            )

                if judgments:
                    language_by_id = {
                        row[0]: row[1] for row in conn.execute(
                            "SELECT cve_id, language FROM documents WHERE cve_id = ANY(%s)",
                            (sorted({row["doc_id"] for row in judgments}),),
                        )
                    }
                    for row in judgments:
                        if row["doc_id"] not in language_by_id:
                            continue
                        query = question_by_id.get(row["query_id"])
                        if (query and query["cross_lingual"].strip() == "1"
                                and row["relevant"] == "1"
                                and language_by_id[row["doc_id"]] == query["query_language"].strip().casefold()):
                            errors.append(
                                f"Cross-lingual question {row['query_id']} has a relevant document "
                                "in the query language."
                            )
                database_summary = {"status": "checked", "filter_selectivity": selectivity}
        except Exception as exc:
            errors.append(f"Database verification failed: {type(exc).__name__}: {exc}")

    summary = {
        "question_count": len(questions),
        "questions_by_language": dict(Counter(row["query_language"].strip().casefold() for row in questions)),
        "cross_lingual_count": len(cross_ids),
        "cross_lingual_ids": cross_ids,
        "meaningfully_filtered_count": len(filtered_ids),
        "meaningfully_filtered_ids": filtered_ids,
        "distinct_meaningful_filters": len(filter_signatures),
        "filter_fields_used": filter_fields,
        "unanswerable_count": len(unanswerable),
        "pool_pair_count": len(pool_rows),
        "judgment_pair_count": len(judgments),
        "relevant_document_count": sum(relevant_by_question.values()),
        "average_relevant_documents_per_question": (
            round(sum(relevant_by_question.values()) / len(questions), 3) if questions else None
        ),
        "judged_pairs_by_question": dict(judgments_by_question),
        "database": database_summary,
        "errors": errors,
        "warnings": warnings,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
