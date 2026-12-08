from __future__ import annotations

import json
import math
import random
import re
import statistics
import time
from pathlib import Path

from .config import PROJECT_ROOT, setting
from .db import connect


K = 10
REPEATS = 3
SAMPLE_SIZE = 200
SEED = 9
TARGET = 0.95
INDEX_NAMES = {"ivfflat": "chunks_ivfflat_cosine_idx", "hnsw": "chunks_hnsw_cosine_idx"}


def _sample(conn):
    groups = {}
    for chunk_id, language in conn.execute(
        "SELECT c.chunk_id, d.language FROM chunks c JOIN documents d USING (document_id) ORDER BY c.chunk_id"
    ):
        groups.setdefault(language, []).append(chunk_id)
    total = sum(map(len, groups.values()))
    if total < SAMPLE_SIZE:
        raise RuntimeError(f"Lab 9 requires at least {SAMPLE_SIZE} ingested chunks; found {total}.")
    counts = {language: divmod(SAMPLE_SIZE * len(ids), total) for language, ids in groups.items()}
    quota = {language: count for language, (count, _) in counts.items()}
    remaining = SAMPLE_SIZE - sum(quota.values())
    for language in sorted(counts, key=lambda lang: (-counts[lang][1], lang))[:remaining]:
        quota[language] += 1
    rng = random.Random(SEED)
    ids = [chunk for lang in sorted(groups) for chunk in rng.sample(groups[lang], quota[lang])]
    rng.shuffle(ids)
    vectors = {
        chunk: (embedding, norm)
        for chunk, embedding, norm in conn.execute(
            "SELECT chunk_id, embedding::text, vector_norm(embedding) FROM chunks WHERE chunk_id = ANY(%s)",
            (ids,),
        )
    }
    return {language: len(ids) for language, ids in groups.items()}, quota, [
        (chunk_id, *vectors[chunk_id]) for chunk_id in ids
    ]


def _plan(conn, query, args):
    return [line for (line,) in conn.execute("EXPLAIN " + query, args)]


def _measure(conn, sample, method, param=None, exact=None):
    query = "SELECT chunk_id FROM chunks ORDER BY embedding <=> %s::vector LIMIT %s"
    expected_index = INDEX_NAMES.get(method)
    with conn.transaction(force_rollback=True):
        if method == "exact":
            conn.execute("SET LOCAL enable_indexscan = off")
            conn.execute("SET LOCAL enable_bitmapscan = off")
        else:
            conn.execute("SET LOCAL enable_seqscan = off")
            conn.execute("SET LOCAL enable_sort = off")
            conn.execute("SET LOCAL hnsw.iterative_scan = off")
            conn.execute("SET LOCAL ivfflat.iterative_scan = off")
            option = "ivfflat.probes" if method == "ivfflat" else "hnsw.ef_search"
            conn.execute("SELECT set_config(%s, %s, true)", (option, str(param)))
        plans = [_plan(conn, query, (embedding, K)) for _, embedding, _ in sample]
        def valid_plan(plan):
            uses = {name for name in INDEX_NAMES.values() if any(name in line for line in plan)}
            return uses == ({expected_index} if expected_index else set())

        failure = next((plan for plan in plans if not valid_plan(plan)), None)
        result = {"search": method, "query_parameter": param, "plan_verified": failure is None, "explain": plans[0]}
        if failure is not None:
            result["failed_explain"] = failure
            return result, []
        elapsed = []
        first_pass = []
        recalls = []
        for pass_number in range(REPEATS + 1):
            for i, (_, embedding, _) in enumerate(sample):
                started = time.perf_counter()
                ids = [row[0] for row in conn.execute(query, (embedding, K))]
                duration = (time.perf_counter() - started) * 1000
                if pass_number == 0:
                    first_pass.append(ids)
                else:
                    elapsed.append(duration)
                    if exact is not None:
                        recalls.append(len(set(ids).intersection(exact[i])) / K)
        result["median_query_ms"] = round(statistics.median(elapsed), 3)
        result["recall_at_10"] = statistics.mean(recalls) if exact is not None else 1.0
        return result, first_pass


def _build(conn, method, options):
    name = INDEX_NAMES[method]
    started = time.perf_counter()
    conn.execute(
        f"CREATE INDEX {name} ON chunks USING {method} (embedding vector_cosine_ops) WITH ({options})"
    )
    seconds = time.perf_counter() - started
    size = conn.execute("SELECT pg_relation_size(%s::regclass)", (name,)).fetchone()[0]
    return {"build_parameters": options, "build_seconds": round(seconds, 3), "index_bytes": size}


def _sweep(conn, sample, exact, method, build, values):
    return [dict(build, **_measure(conn, sample, method, value, exact)[0]) for value in values]


def _filtered_hnsw(conn, sample, total):
    selected = conn.execute("""
        WITH counts AS (
            SELECT 'language' AS field, d.language AS value, count(*) AS matches
            FROM chunks c JOIN documents d USING (document_id) GROUP BY d.language
            UNION ALL
            SELECT 'cve_year', d.cve_year::text, count(*)
            FROM chunks c JOIN documents d USING (document_id)
            WHERE d.cve_year IS NOT NULL GROUP BY d.cve_year
            UNION ALL
            SELECT tags.field, tags.value, count(*)
            FROM chunks c JOIN documents d USING (document_id)
            CROSS JOIN LATERAL (
                SELECT DISTINCT field, value FROM (
                    SELECT 'affected_platforms' AS field, unnest(d.affected_platforms) AS value
                    UNION ALL SELECT 'affected_vendors', unnest(d.affected_vendors)
                    UNION ALL SELECT 'vulnerability_types', unnest(d.vulnerability_types)
                ) tag
            ) tags
            GROUP BY tags.field, tags.value
        )
        SELECT field, value, matches FROM counts WHERE matches >= %s
        ORDER BY matches, field, value LIMIT 1
    """, (K,)).fetchone()
    if selected is None:
        return {"error": "No metadata filter matches enough chunks for this check."}
    field, value, matches = selected
    predicates = {
        "language": "d.language = %s",
        "cve_year": "d.cve_year = %s::integer",
        "affected_platforms": "d.affected_platforms @> ARRAY[%s]::text[]",
        "affected_vendors": "d.affected_vendors @> ARRAY[%s]::text[]",
        "vulnerability_types": "d.vulnerability_types @> ARRAY[%s]::text[]",
    }
    predicate = predicates[field]
    query = f"""SELECT c.chunk_id FROM chunks c JOIN documents d USING (document_id)
                WHERE {predicate} ORDER BY c.embedding <=> %s::vector LIMIT %s"""
    for chunk_id, embedding, _ in sample:
        args = (value, embedding, K)
        with conn.transaction(force_rollback=True):
            conn.execute("SET LOCAL enable_seqscan = off")
            conn.execute("SET LOCAL enable_sort = off")
            conn.execute("SET LOCAL hnsw.ef_search = 40")
            conn.execute("SET LOCAL hnsw.iterative_scan = off")
            before_plan = _plan(conn, query, args)
            if not any(INDEX_NAMES["hnsw"] in line for line in before_plan):
                continue
            before = list(conn.execute(query, args))
            after, after_plan, remedy = before, before_plan, None
            if len(before) < K:
                conn.execute("SET LOCAL hnsw.iterative_scan = strict_order")
                after_plan = _plan(conn, query, args)
                after = list(conn.execute(query, args))
                remedy = "hnsw.iterative_scan = strict_order"
                if len(after) < K:
                    exact_query = query.replace("ORDER BY c.embedding <=> %s::vector",
                                                "ORDER BY (c.embedding <=> %s::vector) + 0.0, c.chunk_id")
                    after_plan = _plan(conn, exact_query, args)
                    after = list(conn.execute(exact_query, args))
                    remedy = "Exact filtered fallback after iterative scan underfilled"
            return {
                "filter": {field: value}, "eligible_chunks": matches, "selectivity": matches / total,
                "k": K, "query_chunk_id": chunk_id, "before": len(before), "after": len(after),
                "remedy": remedy, "before_explain": before_plan, "after_explain": after_plan,
            }
    return {"filter": {field: value}, "eligible_chunks": matches, "selectivity": matches / total,
            "error": "Planner did not use HNSW for the most selective filter."}


def _comparison(exact, configurations):
    table = [exact]
    for method in INDEX_NAMES:
        valid = [row for row in configurations if row["search"] == method and row["plan_verified"]]
        qualifying = [row for row in valid if row["recall_at_10"] >= TARGET]
        if qualifying:
            table.append(qualifying[0])
        else:
            best = max(valid, key=lambda row: row["recall_at_10"], default=None)
            table.append({"search": method, "target_reached": False, "best_observed": best})
    eligible = [row for row in table if row.get("median_query_ms") is not None]
    chosen = min(eligible, key=lambda row: (
        row["median_query_ms"], row.get("index_bytes", 0), row.get("build_seconds", 0)
    ))
    baseline_ms = exact["median_query_ms"]
    rationale = (
        f"{chosen['search']} has the lowest median at the stated recall threshold "
        f"({chosen['median_query_ms']} ms versus {baseline_ms} ms exact). "
        f"Its index uses {chosen.get('index_bytes', 0)} bytes and takes "
        f"{chosen.get('build_seconds', 0)} s to build. Reingesting with alternative chunking requires "
        "remeasuring query performance and accounting for index rebuild costs. At 10× the size, "
        "repeat the benchmark because scan time, index memory and build cost can change the decision."
    )
    return table, chosen["search"], rationale


def benchmark() -> dict:
    output_path = PROJECT_ROOT / Path(setting("INDEX_BENCHMARK_OUTPUT", "reports/lab9_index_benchmark.json"))
    with connect() as conn:
        with conn.transaction():
            conn.execute("LOCK TABLE documents, chunks IN SHARE MODE")
            corpus_by_language, quota, sample = _sample(conn)
            chunks = sum(corpus_by_language.values())
            docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
            lists = min(32768, max(1, round(chunks / 1000 if chunks <= 1_000_000 else math.sqrt(chunks))))
            for name in INDEX_NAMES.values():
                conn.execute(f"DROP INDEX IF EXISTS {name}")
            conn.execute("ANALYZE chunks")
            exact, ground_truth = _measure(conn, sample, "exact")
            if not exact["plan_verified"]:
                raise RuntimeError("The exact reference unexpectedly used a vector index.")
            baseline_memory = conn.execute("SHOW maintenance_work_mem").fetchone()[0]
            conn.execute("""
                SELECT set_config('maintenance_work_mem',
                    (least(greatest(pg_size_bytes(current_setting('maintenance_work_mem')), 536870912),
                           1073741824) / 1024)::text || 'kB', true)
            """)
            memory = conn.execute("SHOW maintenance_work_mem").fetchone()[0]
            notices = []
            conn.add_notice_handler(lambda diag: notices.append(diag.message_primary))
            hnsw = _build(conn, "hnsw", "m = 16, ef_construction = 64")
            graph_notice = next((notice for notice in notices if "no longer fits into" in notice), None)
            tuples = re.search(r"after (\d+) tuples", graph_notice or "")
            configurations = _sweep(conn, sample, ground_truth, "hnsw", hnsw, (40, 64, 100, 200, 400, 800, 1000))
            filtered = _filtered_hnsw(conn, sample, chunks)
            conn.execute(f"DROP INDEX {INDEX_NAMES['hnsw']}")
            ivf_options = f"lists = {lists}"
            ivf = _build(conn, "ivfflat", ivf_options)
            probes = sorted({round(math.sqrt(lists)), lists // 4, lists // 2, lists * 3 // 4, lists - 1})
            configurations += _sweep(conn, sample, ground_truth, "ivfflat", ivf, [
                probe for probe in probes if max(1, round(math.sqrt(lists))) <= probe < lists
            ])
            with conn.transaction(force_rollback=True):
                conn.execute("SET LOCAL enable_indexscan = off")
                conn.execute("SET LOCAL enable_bitmapscan = off")
                exact["explain_with_vector_index_present"] = _plan(
                    conn, "SELECT chunk_id FROM chunks ORDER BY embedding <=> %s::vector LIMIT %s",
                    (sample[0][1], K),
                )
            table, chosen, rationale = _comparison(exact, configurations)
            if chosen != "ivfflat":
                conn.execute(f"DROP INDEX {INDEX_NAMES['ivfflat']}")
            if chosen == "hnsw":
                _build(conn, "hnsw", "m = 16, ef_construction = 64")
            norms = [norm for _, _, norm in sample]
            deviation = max(abs(norm - 1.0) for norm in norms)
            report = {
                "corpus_documents": docs, "corpus_chunks": chunks, "chunks_by_language": corpus_by_language,
                "sample_seed": SEED, "sample_by_language": quota, "k": K,
                "discarded_warmup_passes": 1, "measured_passes": REPEATS,
                "sample_limitation": "Stored passage embeddings query their own corpus and usually retrieve their own chunk. Real users submit shorter questions encoded with the query prefix.",
                "norm_check": {"minimum": min(norms), "maximum": max(norms), "max_deviation_from_one": deviation,
                               "normalized": deviation <= 1e-5, "operator": "<=>",
                               "operator_class": "vector_cosine_ops",
                               "justification": f"Maximum observed deviation from unit norm is {deviation:.3g}. Cosine distance matches the baseline and measures direction independently of vector length."},
                "exact_top_10": [
                    {"query_chunk_id": chunk_id, "norm": norm, "chunk_ids": ids,
                     "self_retrieved_first": bool(ids and ids[0] == chunk_id)}
                    for (chunk_id, _, norm), ids in zip(sample, ground_truth)
                ],
                "ivfflat_lists_rule": "rows / 1000 up to 1 million; sqrt(rows) above, rounded and capped at 32768",
                "ivfflat_build": ivf, "hnsw_build": hnsw,
                "maintenance_work_mem_before": baseline_memory, "maintenance_work_mem_used": memory,
                "hnsw_graph_notice": graph_notice,
                "hnsw_graph_notice_after_tuples": int(tuples[1]) if tuples else None,
                "target_recall": TARGET, "table_2": table, "all_configurations": configurations,
                "decision": {"index": chosen, "rationale": rationale},
                "filtered_hnsw": filtered,
            }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Lab 9 benchmark written to {output_path}. Selected search: {chosen}.")
    return report
