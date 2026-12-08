from __future__ import annotations

import re

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from .config import setting
from .db import connect, vector_literal


@lru_cache(maxsize=2)
def _model(model_name: str) -> SentenceTransformer:
    return SentenceTransformer(model_name, trust_remote_code=False)


CVE_ID_RE = re.compile(r"\b(CVE-\d{4}-\d+)\b", re.I)

def embed_query(query: str) -> list[float]:
    model_name = setting("MODEL_NAME", "intfloat/multilingual-e5-base")
    prefix = setting("QUERY_PREFIX", "query: ")
    encoded = _model(model_name).encode([prefix + query], normalize_embeddings=True, show_progress_bar=False)[0]
    return [float(value) for value in encoded]


def _filters(filters: dict | None, alias: str = "d") -> tuple[str, list]:
    filters = filters or {}
    clauses = []
    params = []
    language = filters.get("language")
    if language:
        if isinstance(language, (list, tuple, set)):
            clauses.append(f"{alias}.language = ANY(%s)")
            params.append(list(language))
        else:
            clauses.append(f"{alias}.language = %s")
            params.append(language)
    year = filters.get("cve_year")
    if year is not None:
        if isinstance(year, dict):
            if year.get("min") is not None:
                clauses.append(f"{alias}.cve_year >= %s")
                params.append(int(year["min"]))
            if year.get("max") is not None:
                clauses.append(f"{alias}.cve_year <= %s")
                params.append(int(year["max"]))
        elif isinstance(year, (list, tuple)) and len(year) == 2:
            clauses.append(f"{alias}.cve_year BETWEEN %s AND %s")
            params.extend([int(year[0]), int(year[1])])
        else:
            clauses.append(f"{alias}.cve_year = %s")
            params.append(int(year))
    for key, column in (("affected_platforms", "affected_platforms"), ("affected_vendors", "affected_vendors"), ("vulnerability_types", "vulnerability_types")):
        values = filters.get(key)
        if values:
            if isinstance(values, str):
                values = [values.casefold() if key == "affected_platforms" else values]
            values = [str(value).casefold() if key == "affected_platforms" else str(value) for value in values]
            clauses.append(f"{alias}.{column} @> %s::text[]")
            params.append(values)
    system_contains = filters.get("affected_system_contains")
    if system_contains:
        clauses.append(f"{alias}.affected_system_label ILIKE %s")
        params.append("%" + str(system_contains).replace("%", "\\%").replace("_", "\\_") + "%")
    return (" AND ".join(clauses) if clauses else "TRUE", params)


def _dedupe_documents(rows: list[dict], limit: int) -> list[dict]:
    seen = set()
    out = []
    for row in rows:
        if row["cve_id"] in seen:
            continue
        seen.add(row["cve_id"])
        out.append(row)
        if len(out) >= limit:
            break
    return out


def search_cve_id(conn, cve_id: str, k: int = 5, filters: dict | None = None) -> list[dict]:
    filter_sql, filter_params = _filters(filters)
    with conn.transaction():
        cursor = conn.execute(
            f"""SELECT d.cve_id, d.language, d.title, d.source_url, d.cve_year,
                       d.affected_system_label, d.affected_platforms, d.affected_vendors,
                       d.vulnerability_types, c.document_id, c.chunk_id, c.chunk_index,
                       c.content, NULL::float8 AS distance
                FROM chunks c JOIN documents d USING (document_id)
                WHERE d.cve_id = %s AND {filter_sql}
                ORDER BY c.chunk_index
                LIMIT %s""",
            (cve_id.upper(), *filter_params, max(k * 4, k)),
        )
        rows = cursor.fetchall()
        names = [desc.name for desc in cursor.description]
    results = _dedupe_documents([dict(zip(names, row)) for row in rows], k)
    for row in results:
        row["score"] = 1.0
        row["underfilled"] = False
        row["hnsw_filter_fallback"] = False
    return results

RESULT_COLUMNS = """d.cve_id, d.language, d.title, d.source_url, d.cve_year,
    d.affected_system_label, d.affected_platforms, d.affected_vendors,
    d.vulnerability_types, c.document_id, c.chunk_id, c.chunk_index, c.content"""


def _vector_settings(conn, index_mode, filters, ef_search, ivf_probes, hnsw_iterative=True):
    if index_mode in {"hnsw", "auto"}:
        conn.execute("SELECT set_config('hnsw.ef_search', %s, true)", (str(int(ef_search)),))
        if filters:
            mode = "strict_order" if hnsw_iterative else "off"
            conn.execute("SELECT set_config('hnsw.iterative_scan', %s, true)", (mode,))
    elif index_mode == "ivfflat":
        conn.execute("SELECT set_config('ivfflat.probes', %s, true)", (str(int(ivf_probes)),))
        if filters:
            conn.execute("SET LOCAL ivfflat.iterative_scan = relaxed_order")
            conn.execute("SET LOCAL ivfflat.max_probes = 32768")
    elif index_mode != "exact":
        raise ValueError(f"Unknown vector search mode: {index_mode}")


def _vector_query(query_vector, k, filters, index_mode):
    filter_sql, filter_params = _filters(filters)
    # Ordering by an expression forces an exact sort while letting filters use their indexes.
    order = "distance + 0.0, chunk_id" if index_mode == "exact" else "distance"
    return (
        f"""SELECT * FROM (
                SELECT {RESULT_COLUMNS}, c.embedding <=> %s::vector AS distance
                FROM chunks c JOIN documents d USING (document_id)
                WHERE {filter_sql}
            ) candidates ORDER BY {order} LIMIT %s""",
        (vector_literal(query_vector), *filter_params, k),
    )


def _text_query(query, k, filters):
    filter_sql, filter_params = _filters(filters)
    branches = []
    params = []
    for language, config in (("en", "english"), ("es", "spanish")):
        branches.append(f"""
            SELECT {RESULT_COLUMNS}, ts_rank_cd(c.search_vector, q.tsq) AS score
            FROM chunks c JOIN documents d USING (document_id)
            CROSS JOIN websearch_to_tsquery('pg_catalog.{config}', %s) AS q(tsq)
            WHERE c.language = %s AND c.search_vector @@ q.tsq AND {filter_sql}
        """)
        params.extend((query, language, *filter_params))
    return " UNION ALL ".join(branches) + " ORDER BY score DESC, chunk_id LIMIT %s", (*params, k)


def _rows(conn, query, params, plans=None, label=None):
    if plans is not None:
        plans.append({"mode": label, "plan": [
            line for (line,) in conn.execute("EXPLAIN " + query, params)
        ]})
    cursor = conn.execute(query, params)
    names = [desc.name for desc in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def search_vector(conn, query_vector: list[float], k: int = 10, filters: dict | None = None,
                  index_mode: str = "auto", ef_search: int = 100, ivf_probes: int = 8,
                  fallback_on_underfill: bool = True, hnsw_iterative: bool = True,
                  plans: list | None = None) -> list[dict]:
    query, params = _vector_query(query_vector, max(k * 4, k), filters, index_mode)
    with conn.transaction():
        _vector_settings(conn, index_mode, filters, ef_search, ivf_probes, hnsw_iterative)
        rows = _rows(conn, query, params, plans, "vector")

    results = _dedupe_documents(rows, k)
    underfilled = bool(filters) and len(results) < k
    if index_mode in {"hnsw", "auto"} and underfilled and fallback_on_underfill:
        exact = search_vector(conn, query_vector, k, filters, index_mode="exact",
                              fallback_on_underfill=False, plans=plans)
        for row in exact:
            row["hnsw_filter_fallback"] = True
        return exact
    for row in results:
        row["hnsw_filter_fallback"] = False
        row["underfilled"] = underfilled
        row["score"] = 1.0 - float(row["distance"])
    return results


def search_full_text(conn, query: str, k: int = 10, filters: dict | None = None,
                     plans: list | None = None) -> list[dict]:
    sql, params = _text_query(query, max(k * 4, k), filters)
    return _dedupe_documents(_rows(conn, sql, params, plans, "full_text"), k)


def _search_hybrid(conn, query, query_vector, k, filters, index_mode, ef_search, ivf_probes, plans):
    candidates = max(3 * k, 10)
    vector_sql, vector_args = _vector_query(query_vector, candidates * 4, filters, index_mode)
    text_sql, text_args = _text_query(query, candidates * 4, filters)
    sql = f"""
        WITH vector_chunks AS MATERIALIZED ({vector_sql}),
        text_chunks AS MATERIALIZED ({text_sql}),
        vector_docs AS (
            SELECT DISTINCT ON (cve_id) * FROM vector_chunks
            ORDER BY cve_id, distance, chunk_id
        ), text_docs AS (
            SELECT DISTINCT ON (cve_id) * FROM text_chunks
            ORDER BY cve_id, score DESC, chunk_id
        ), v AS MATERIALIZED (
            SELECT *, row_number() OVER (ORDER BY distance, chunk_id) AS rank
            FROM vector_docs ORDER BY distance, chunk_id LIMIT %s
        ), t AS MATERIALIZED (
            SELECT *, row_number() OVER (ORDER BY score DESC, chunk_id) AS rank
            FROM text_docs ORDER BY score DESC, chunk_id LIMIT %s
        ), fused AS (
            SELECT coalesce(v.cve_id, t.cve_id) AS cve_id,
                   coalesce(v.chunk_id, t.chunk_id) AS chunk_id,
                   v.rank AS vector_rank, t.rank AS text_rank,
                   coalesce(1.0 / (60 + v.rank), 0) + coalesce(1.0 / (60 + t.rank), 0) AS rrf_score,
                   v.distance, coalesce(1.0 - v.distance, t.score) AS score
            FROM v FULL JOIN t USING (cve_id)
        )
        SELECT {RESULT_COLUMNS}, f.vector_rank, f.text_rank, f.rrf_score::float8,
               f.distance, f.score, (SELECT count(*) FROM v) AS vector_count
        FROM fused f JOIN chunks c USING (chunk_id) JOIN documents d ON d.document_id = c.document_id
        ORDER BY f.rrf_score DESC, f.cve_id LIMIT %s
    """
    with conn.transaction():
        _vector_settings(conn, index_mode, filters, ef_search, ivf_probes)
        rows = _rows(conn, sql, (*vector_args, *text_args, candidates, candidates, k), plans, "hybrid")
    if filters and index_mode in {"hnsw", "auto"} and (not rows or rows[0]["vector_count"] < candidates):
        rows = _search_hybrid(conn, query, query_vector, k, filters, "exact", ef_search, ivf_probes, plans)
        for row in rows:
            row["hnsw_filter_fallback"] = True
    for row in rows:
        row.pop("vector_count", None)
    return rows


def retrieve(query: str, mode: str = "hybrid", k: int = 5, filters: dict | None = None,
             index_mode: str = "auto", ef_search: int = 100, ivf_probes: int = 8,
             plans: list | None = None) -> list[dict]:
    if mode not in {"vector", "full_text", "hybrid"}:
        raise ValueError("mode must be vector, full_text, or hybrid")
    if k < 1:
        raise ValueError("k must be positive")
    identifier = CVE_ID_RE.search(query)
    if identifier:
        with connect() as conn:
            return search_cve_id(conn, identifier.group(1), k, filters)
    query_vector = embed_query(query) if mode in {"vector", "hybrid"} else None
    with connect() as conn:
        if mode == "vector":
            return search_vector(conn, query_vector, k, filters, index_mode, ef_search, ivf_probes, plans=plans)
        if mode == "full_text":
            return search_full_text(conn, query, k, filters, plans=plans)
        return _search_hybrid(conn, query, query_vector, k, filters, index_mode, ef_search, ivf_probes, plans)
