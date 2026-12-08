from __future__ import annotations

import csv
import json
import math
import random
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.config import PROJECT_ROOT, setting
from rag.db import connect
from rag.retrieval import CVE_ID_RE, _filters, retrieve


QUESTION_FIELDS = ("query_id", "query", "query_language", "cross_lingual", "filters", "source_doc")
UNANSWERABLE_FIELDS = ("query_id", "query", "query_language")
POOL_FIELDS = ("query_id", "query", "doc_id", "title", "language", "best_chunk", "relevant")
RUN_FIELDS = ("run_id", "created_at", "query_id", "mode", "position", "doc_id", "chunk_id")
MODES = ("vector", "full_text", "hybrid")
VECTOR_INDEX_NAMES = ("chunks_hnsw_cosine_idx", "chunks_ivfflat_cosine_idx")
ALLOWED_FILTERS = {
    "language", "cve_year", "affected_platforms", "affected_vendors",
    "vulnerability_types", "affected_system_contains",
}


def _path(env_name: str, default: str) -> Path:
    configured = Path(setting(env_name, default))
    return configured if configured.is_absolute() else PROJECT_ROOT / configured


def _read_csv(path: Path, fields: tuple[str, ...]) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required file not found: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError(f"{path} must have these columns in this order: {', '.join(fields)}")
        rows = list(reader)
    return rows


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _has_meaningful_filter(filters: dict) -> bool:
    return any(key != "language" for key in filters)


def _load_questions() -> list[dict]:
    rows = _read_csv(_path("LAB10_QUESTIONS", "data/golden_set/questions.csv"), QUESTION_FIELDS)
    if not rows:
        raise ValueError("questions.csv contains no questions.")

    questions = []
    seen = set()
    for row in rows:
        query_id = row["query_id"].strip()
        query = row["query"].strip()
        language = row["query_language"].strip().casefold()
        cross_lingual = row["cross_lingual"].strip()
        source_doc = row["source_doc"].strip()
        if not query_id.isdecimal() or int(query_id) < 1 or query_id in seen:
            raise ValueError(f"query_id is empty or duplicated: {query_id!r}")
        seen.add(query_id)
        if not query or language not in {"en", "es"}:
            raise ValueError(f"Question {query_id} needs non-empty text and query_language en or es.")
        if CVE_ID_RE.search(query):
            raise ValueError(f"Question {query_id} contains a CVE identifier. Review Lab 10 guideline 1.2.")
        if cross_lingual not in {"0", "1"}:
            raise ValueError(f"Question {query_id} cross_lingual must be 0 or 1.")
        try:
            filters = json.loads(row["filters"]) if row["filters"].strip() else {}
        except json.JSONDecodeError as exc:
            raise ValueError(f"Question {query_id} has invalid filters JSON: {exc}") from exc
        if not isinstance(filters, dict):
            raise ValueError(f"Question {query_id} filters must be a JSON object.")
        unknown_filters = set(filters) - ALLOWED_FILTERS
        if unknown_filters:
            raise ValueError(f"Question {query_id} uses unsupported filters: {sorted(unknown_filters)}.")
        if cross_lingual == "1" and "language" in filters:
            raise ValueError(f"Cross-lingual question {query_id} must not use a language filter.")
        if not CVE_ID_RE.fullmatch(source_doc):
            raise ValueError(f"Question {query_id} needs a stable CVE source_doc identifier.")
        questions.append({
            **row, "query_id": query_id, "query": query, "query_language": language,
            "cross_lingual": int(cross_lingual), "filters": filters, "source_doc": source_doc,
        })

    required_cross = math.ceil(len(questions) * 0.20)
    cross_count = sum(question["cross_lingual"] for question in questions)
    filtered_count = sum(_has_meaningful_filter(question["filters"]) for question in questions)
    if cross_count < required_cross:
        raise ValueError(f"Need at least {required_cross} cross-lingual questions. Found {cross_count}.")
    if filtered_count < 20:
        raise ValueError(f"Need at least 20 questions with a meaningful metadata filter. Found {filtered_count}.")

    no_answer = _read_csv(_path("LAB10_UNANSWERABLE", "data/golden_set/unanswerable.csv"), UNANSWERABLE_FIELDS)
    if len(no_answer) != 5 or {row["query_id"] for row in no_answer} != {f"U{i}" for i in range(1, 6)}:
        raise ValueError("unanswerable.csv must contain exactly U1 through U5.")
    if any(not row["query"].strip() or row["query_language"].strip().casefold() not in {"en", "es"}
           for row in no_answer):
        raise ValueError("Each unanswerable question needs text and language en or es.")
    return questions


def _check_questions_in_database(conn, questions: list[dict]) -> tuple[int, dict]:
    chunk_count = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    if chunk_count == 0:
        raise RuntimeError("The cybersecurity_rag schema has no ingested chunks.")

    selectivity = {}
    document_count = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
    for question in questions:
        filter_sql, filter_params = _filters(question["filters"])
        row = conn.execute(
            f"SELECT language FROM documents d WHERE d.cve_id = %s AND {filter_sql}",
            (question["source_doc"], *filter_params),
        ).fetchone()
        if row is None:
            raise ValueError(
                f"Source {question['source_doc']} for {question['query_id']} is missing "
                "or does not satisfy its filter."
            )
        if question["cross_lingual"] and row[0] == question["query_language"]:
            raise ValueError(
                f"Source {question['source_doc']} for {question['query_id']} has the "
                "same language as the question."
            )
        if question["filters"]:
            total = conn.execute(
                f"SELECT count(*) FROM documents d WHERE {filter_sql}", filter_params
            ).fetchone()[0]
            selectivity[question["query_id"]] = {
                "filter": question["filters"],
                "matching_documents": total,
                "corpus_documents": document_count,
                "fraction": total / max(1, document_count),
                "source_satisfies_filter": True,
            }
    return chunk_count, selectivity


def _retrieve_five(question: dict, mode: str, chunk_count: int) -> tuple[list[dict], list[dict]]:
    request_size = 5
    maximum_request = max(5, math.ceil(chunk_count / 4))
    plans = []
    attempts = []
    while True:
        found = retrieve(
            question["query"], mode=mode, k=request_size, filters=question["filters"],
            index_mode="exact", plans=plans if mode in {"vector", "hybrid"} else None,
        )
        attempts.append({"requested_documents": request_size, "returned_documents": len(found)})
        unique = []
        seen = set()
        for row in found:
            doc_id = row["cve_id"]
            if doc_id not in seen:
                unique.append(row)
                seen.add(doc_id)
            if len(unique) == 5:
                break
        if len(unique) == 5 or request_size >= maximum_request or not found:
            break
        request_size = min(request_size * 2, maximum_request)

    for captured in plans:
        plan_text = "\n".join(captured.get("plan", []))
        if any(name in plan_text for name in VECTOR_INDEX_NAMES):
            raise RuntimeError(
                f"{mode} search for question {question['query_id']} used a vector index "
                "while building the baseline pool."
            )
    return unique, plans, {
        "attempts": attempts, "unique_documents": len(unique),
        "exhausted_corpus": len(unique) < 5,
    }


def _document_for_pool(conn, doc_id: str) -> dict:
    row = conn.execute(
        """SELECT d.cve_id, d.title, d.language, c.content, c.chunk_id
           FROM documents d JOIN chunks c USING (document_id)
           WHERE d.cve_id = %s ORDER BY c.chunk_index LIMIT 1""",
        (doc_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Document does not exist or has no chunks: {doc_id}")
    return {"cve_id": row[0], "title": row[1] or "", "language": row[2],
            "content": row[3], "chunk_id": row[4]}


def _existing_pool(path: Path) -> dict[tuple[str, str], dict]:
    if not path.exists():
        return {}
    rows = _read_csv(path, POOL_FIELDS)
    existing = {}
    for row in rows:
        key = (row["query_id"], row["doc_id"])
        if key in existing:
            raise ValueError(f"Existing pool contains duplicate pair {key}.")
        relevance = row["relevant"].strip()
        if relevance not in {"", "0", "1"}:
            raise ValueError(f"Existing pool has invalid relevance for {key}.")
        existing[key] = row
    return existing


def main() -> None:
    questions = _load_questions()
    pool_path = _path("LAB10_POOL_TO_JUDGE", "data/golden_set/pool_to_judge.csv")
    runs_path = _path("LAB10_POOL_RUNS", "data/golden_set/pool_runs.csv")
    existing_pool = _existing_pool(pool_path)
    new_pool = dict(existing_pool)
    new_runs = []
    plans_report = []
    retrieval_coverage = []
    run_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    with connect() as conn:
        chunk_count, filter_selectivity = _check_questions_in_database(conn, questions)
        source_rows = {}
        for question in questions:
            source = _document_for_pool(conn, question["source_doc"])
            source_rows[question["query_id"]] = source
            for mode in MODES:
                hits, plans, coverage = _retrieve_five(question, mode, chunk_count)
                retrieval_coverage.append({"query_id": question["query_id"], "mode": mode, **coverage})
                plans_report.extend({
                    "query_id": question["query_id"], "mode": mode, **plan
                } for plan in plans)
                for position, hit in enumerate(hits, start=1):
                    doc_id = hit["cve_id"]
                    pair = (question["query_id"], doc_id)
                    previous = new_pool.get(pair, {})
                    relevance = previous.get("relevant", "")
                    if doc_id == question["source_doc"]:
                        if relevance == "0":
                            raise ValueError(
                                f"Source document {doc_id} is marked irrelevant for "
                                f"{question['query_id']} in the existing pool."
                            )
                        relevance = "1"
                    new_pool[pair] = {
                        "query_id": question["query_id"], "query": question["query"],
                        "doc_id": doc_id, "title": hit.get("title") or "",
                        "language": hit["language"], "best_chunk": hit.get("content") or "",
                        "relevant": relevance,
                    }
                    new_runs.append({
                        "run_id": run_id, "created_at": created_at,
                        "query_id": question["query_id"], "mode": mode,
                        "position": position, "doc_id": doc_id, "chunk_id": hit["chunk_id"],
                    })

            source = source_rows[question["query_id"]]
            source_pair = (question["query_id"], question["source_doc"])
            previous = new_pool.get(source_pair, {})
            if previous.get("relevant") == "0":
                raise ValueError(
                    f"Source document {question['source_doc']} is marked irrelevant "
                    f"for {question['query_id']} in the existing pool."
                )
            new_pool[source_pair] = {
                "query_id": question["query_id"], "query": question["query"],
                "doc_id": question["source_doc"], "title": source["title"],
                "language": source["language"], "best_chunk": source["content"], "relevant": "1",
            }
            new_runs.append({
                "run_id": run_id, "created_at": created_at,
                "query_id": question["query_id"], "mode": "source",
                "position": "", "doc_id": question["source_doc"], "chunk_id": source["chunk_id"],
            })

    judged_rows = list(new_pool.values())
    random.SystemRandom().shuffle(judged_rows)
    _write_csv(pool_path, POOL_FIELDS, judged_rows)

    old_runs = _read_csv(runs_path, RUN_FIELDS) if runs_path.exists() else []
    _write_csv(runs_path, RUN_FIELDS, old_runs + new_runs)

    plans_path = PROJECT_ROOT / "reports" / "lab10_pool_plans.json"
    plans_path.parent.mkdir(parents=True, exist_ok=True)
    plans_path.write_text(json.dumps({
        "run_id": run_id, "created_at": created_at, "plans": plans_report,
        "filter_selectivity": filter_selectivity,
        "retrieval_coverage": retrieval_coverage,
        "note": "The judge CSV contains no search mode or result position. Pool provenance is in pool_runs.csv.",
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Pool updated with {len(new_pool)} unique question-document pairs.")
    print(f"Judging file: {pool_path}")
    print(f"Mode and rank history: {runs_path}")
    print(f"Exact-search plans and filter selectivity: {plans_path}")


if __name__ == "__main__":
    main()
