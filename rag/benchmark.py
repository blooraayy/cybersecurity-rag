from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from .config import golden_set_path, setting
from .db import connect
from .retrieval import embed_query, search_vector


K = 10
REPEATS = 3


def _load_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _index_size(conn, name: str) -> int:
    return conn.execute("SELECT pg_relation_size(%s::regclass)", (f"cybersecurity_rag.{name}",)).fetchone()[0]


def _drop_vector_indexes(conn) -> None:
    for name in ("chunks_hnsw_cosine_idx", "chunks_ivfflat_cosine_idx"):
        conn.execute(f"DROP INDEX IF EXISTS cybersecurity_rag.{name}")


def _measure_config(conn, questions: list[dict], query_vectors: list[list[float]], exact: list[list[dict]],
                    index_mode: str, settings: dict) -> dict:
    recalls = []
    gold_hits = []
    elapsed = []
    underfilled_ids = set()
    filtered_ids = set()
    for question, query_vector, exact_rows in zip(questions, query_vectors, exact):
        filters = question.get("filters") or {}
        for _ in range(REPEATS + 1):
            started = time.perf_counter()
            rows = search_vector(
                conn, query_vector, K, filters, index_mode=index_mode,
                ef_search=settings.get("ef_search", 100),
                ivf_probes=settings.get("probes", 8),
                fallback_on_underfill=False,
                hnsw_iterative=settings.get("iterative", True),
            )
            duration = (time.perf_counter() - started) * 1000
            if duration >= 0 and _ == 0:
                continue  # warmup
            elapsed.append(duration)
            exact_ids = {row["cve_id"] for row in exact_rows}
            found_ids = {row["cve_id"] for row in rows}
            recalls.append(len(exact_ids & found_ids) / max(1, len(exact_ids)))
            expected = set(question.get("expected_cve_ids", []))
            gold_hits.append(bool(expected & found_ids))
            if filters:
                filtered_ids.add(question["id"])
                if len(rows) < len(exact_rows):
                    underfilled_ids.add(question["id"])

    return {
        "index_mode": index_mode,
        **settings,
        "mean_recall_at_10_vs_exact": round(statistics.mean(recalls), 4) if recalls else 0.0,
        "median_query_ms": round(statistics.median(elapsed), 3) if elapsed else None,
        "p95_query_ms": round(sorted(elapsed)[max(0, int(len(elapsed) * 0.95) - 1)], 3) if elapsed else None,
        "provisional_expected_cve_hit_rate": round(sum(gold_hits) / max(1, len(gold_hits)), 4),
        "filtered_queries_underfilled": len(underfilled_ids),
        "underfilled_question_ids": sorted(underfilled_ids),
        "filtered_query_count": len(filtered_ids),
    }


def benchmark() -> dict:
    questions_path = golden_set_path()
    questions = _load_questions(questions_path)
    if not questions:
        raise RuntimeError(f"No questions found in {questions_path}")
    query_vectors = [embed_query(question["question"]) for question in questions]
    output_path = Path(setting("INDEX_BENCHMARK_OUTPUT", "reports/index_benchmark.json"))
    if not output_path.is_absolute():
        from .config import PROJECT_ROOT
        output_path = PROJECT_ROOT / output_path

    with connect() as conn:
        chunks = conn.execute("SELECT count(*) FROM cybersecurity_rag.chunks").fetchone()[0]
        docs = conn.execute("SELECT count(*) FROM cybersecurity_rag.documents").fetchone()[0]
        if chunks == 0:
            raise RuntimeError("No chunks in PostgreSQL; run the idempotent ingestion first.")
        lists = max(1, round(chunks / 1000)) if chunks <= 1_000_000 else round(chunks ** 0.5)
        lists = min(32768, lists)
        _drop_vector_indexes(conn)
        conn.execute("ANALYZE cybersecurity_rag.chunks")

        exact = []
        exact_elapsed = []
        for question, vector in zip(questions, query_vectors):
            measurements = []
            rows = None
            for _ in range(REPEATS + 1):
                started = time.perf_counter()
                rows = search_vector(conn, vector, K, question.get("filters") or {}, index_mode="exact")
                ms = (time.perf_counter() - started) * 1000
                if _:
                    measurements.append(ms)
            exact.append(rows or [])
            exact_elapsed.extend(measurements)

        exact_stats = {
            "index_mode": "exact",
            "recall_at_10": 1.0,
            "median_query_ms": round(statistics.median(exact_elapsed), 3) if exact_elapsed else None,
            "p95_query_ms": round(sorted(exact_elapsed)[max(0, int(len(exact_elapsed) * 0.95) - 1)], 3) if exact_elapsed else None,
        }

        results = []
        ivf_name = "chunks_ivfflat_cosine_idx"
        conn.execute(f"CREATE INDEX {ivf_name} ON cybersecurity_rag.chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = {lists})")
        conn.execute("ANALYZE cybersecurity_rag.chunks")
        ivf_size = _index_size(conn, ivf_name)
        probes = sorted({1, max(1, round(lists ** 0.5)), max(1, round(lists ** 0.75)), max(1, lists // 2)})
        for value in probes:
            if value >= lists:
                continue  # probes=lists becomes an exact scan and does not test IVFFlat.
            results.append(_measure_config(conn, questions, query_vectors, exact, "ivfflat", {"probes": value, "lists": lists, "index_bytes": ivf_size}))
        conn.execute(f"DROP INDEX cybersecurity_rag.{ivf_name}")

        hnsw_name = "chunks_hnsw_cosine_idx"
        conn.execute(f"CREATE INDEX {hnsw_name} ON cybersecurity_rag.chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
        conn.execute("ANALYZE cybersecurity_rag.chunks")
        hnsw_size = _index_size(conn, hnsw_name)
        for ef in (40, 64, 100, 200, 400):
            for iterative in (False, True):
                results.append(_measure_config(conn, questions, query_vectors, exact, "hnsw", {"ef_search": ef, "iterative": iterative, "m": 16, "ef_construction": 64, "index_bytes": hnsw_size}))

    max_by_type = {
        name: max((r["mean_recall_at_10_vs_exact"] for r in results if r["index_mode"] == name), default=0.0)
        for name in ("ivfflat", "hnsw")
    }
    common_recall = min(max_by_type.values()) if max_by_type else 0.0
    matched = {}
    for name in ("ivfflat", "hnsw"):
        candidates = [r for r in results if r["index_mode"] == name and r["mean_recall_at_10_vs_exact"] >= common_recall - 0.02]
        matched[name] = min(candidates, key=lambda r: r["median_query_ms"] or float("inf")) if candidates else None

    report = {
        "corpus_documents": docs,
        "corpus_chunks": chunks,
        "questions": len(questions),
        "k": K,
        "repeats_after_warmup": REPEATS,
        "method": "Exact filtered vector search is the recall@10 reference. Approximate indexes are compared at the highest common observed recall, within a 0.02 tolerance. Latencies are local query times and exclude model encoding.",
        "ivfflat_lists_formula": "rows/1000 for up to 1M rows",
        "exact": exact_stats,
        "configurations": results,
        "highest_common_approx_recall": round(common_recall, 4),
        "fastest_at_common_recall": matched,
        "hnsw_filtered_scan_note": "filtered_query_underfilled counts approximate results below the exact filtered result count; iterative scans are measured both off and on.",
        "warning": "The present six-question file is a proposal seed set, not the frozen ~50-question evaluation set; index recall/latency is provisional until that set is frozen.",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report
