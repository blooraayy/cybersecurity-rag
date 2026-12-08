from __future__ import annotations

import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.benchmark import INDEX_NAMES, K
from rag.config import PROJECT_ROOT, setting
from rag.db import connect
from rag.retrieval import retrieve


def main():
    report_path = PROJECT_ROOT / Path(setting("INDEX_BENCHMARK_OUTPUT", "reports/lab9_index_benchmark.json"))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    question = "¿Qué registros describen vulnerabilidades de Android?"
    modes = ("vector", "full_text", "hybrid")
    chosen = report["decision"]["index"]
    selected = next(row for row in report["table_2"] if row["search"] == chosen)
    chosen_settings = {}
    if chosen == "hnsw":
        chosen_settings["ef_search"] = selected["query_parameter"]
    if chosen == "ivfflat":
        chosen_settings["ivf_probes"] = selected["query_parameter"]
    evidence = {
        "question": question,
        "three_modes": {mode: retrieve(question, mode=mode, k=K, index_mode="exact") for mode in modes},
        "cross_lingual_question": "Which records describe Android vulnerabilities?",
        "cross_lingual_filter": {"language": "es"},
        "cross_lingual_modes": {
            mode: retrieve("Which records describe Android vulnerabilities?", mode=mode, k=K,
                           filters={"language": "es"}, index_mode="exact")
            for mode in modes
        },
    }
    filter_evidence = report["filtered_hnsw"]
    if "error" in filter_evidence or filter_evidence["after"] < K:
        raise RuntimeError(f"Lab 9 filtered HNSW check is incomplete: {filter_evidence}")
    filters = filter_evidence["filter"]
    evidence["filtered_example"] = {
        "question": question, "filters": filters, "index_mode": chosen,
        "results": {mode: retrieve(question, mode=mode, k=K, filters=filters,
                                   index_mode=chosen, **chosen_settings) for mode in modes},
    }

    candidate_count = max(3 * K, 10)
    candidate_ids = {
        row["chunk_id"] for mode in ("vector", "full_text")
        for row in retrieve(question, mode=mode, k=candidate_count, index_mode="exact")
    }
    hybrid_ids = {row["chunk_id"] for row in evidence["three_modes"]["hybrid"]}
    evidence["hybrid_candidates_verified"] = bool(hybrid_ids) and hybrid_ids <= candidate_ids
    if not evidence["hybrid_candidates_verified"]:
        raise RuntimeError("The hybrid result contains a chunk outside the vector and text candidate sets.")

    with connect() as conn:
        samples = conn.execute("""
            SELECT language, chunk_id, left(content, 250), left(search_vector::text, 300)
            FROM (
                SELECT *, row_number() OVER (PARTITION BY language ORDER BY chunk_id) AS sample_rank
                FROM chunks
            ) c WHERE sample_rank <= 3 ORDER BY language, chunk_id
        """).fetchall()
        examples = conn.execute("""
            SELECT 'en', to_tsvector('english', 'the vulnerabilities')::text,
                   to_tsvector('english', 'the vulnerabilities') @@ websearch_to_tsquery('english', 'vulnerability')
            UNION ALL
            SELECT 'es', to_tsvector('spanish', 'las vulnerabilidades')::text,
                   to_tsvector('spanish', 'las vulnerabilidades') @@ websearch_to_tsquery('spanish', 'vulnerabilidad')
        """).fetchall()
    evidence["full_text_samples"] = [
        {"language": lang, "chunk_id": chunk_id, "text_excerpt": content, "lexemes_excerpt": lexemes}
        for lang, chunk_id, content, lexemes in samples
    ]
    evidence["full_text_morphology"] = [
        {"language": lang, "lexemes": lexemes, "singular_matches_plural": match}
        for lang, lexemes, match in examples
    ]
    if not all(row[2] for row in examples):
        raise RuntimeError("Singular/plural matching did not pass in both languages.")

    exact_plan = report["table_2"][0]["explain_with_vector_index_present"]
    index_plan = next(
        (row["explain"] for row in report["all_configurations"] if row["plan_verified"]), None,
    )
    if any(name in line for name in INDEX_NAMES.values() for line in exact_plan) or not index_plan:
        raise RuntimeError("Both a forced exact plan and an approximate index plan are required.")

    fields = ("search", "build_parameters", "build_seconds", "index_bytes", "query_parameter",
              "median_query_ms", "recall_at_10")
    table = [
        "| " + " | ".join(fields) + " |",
        "| " + " | ".join("---" for _ in fields) + " |",
    ]
    for row in report["table_2"]:
        source = row.get("best_observed") or row
        values = [str(source.get(field, "—")) for field in fields]
        if row.get("target_reached") is False:
            values[-1] += " (target not reached)"
        table.append("| " + " | ".join(values) + " |")
    summary = "\n".join([
        "# Lab 9", "", "## Vector norms", "", report["norm_check"]["justification"],
        "", "## Table 2", "", *table, "", report["decision"]["rationale"], "",
        "## EXPLAIN", "", "### Forced exact", "", "```text", *exact_plan, "```", "",
        "### Approximate index", "", "```text", *index_plan, "```", "",
    ])
    destination = PROJECT_ROOT / "output" / "lab9.zip"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        archive.writestr("Lab9_results.md", summary)
        archive.write(report_path, "index_benchmark.json")
        archive.writestr("retrieval_examples.json", json.dumps(evidence, indent=2, ensure_ascii=False))
        archive.write(PROJECT_ROOT / "sql" / "schema.sql", "schema.sql")
    print(destination)


if __name__ == "__main__":
    main()
