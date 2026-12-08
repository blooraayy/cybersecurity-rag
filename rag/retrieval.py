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

def search_vector(conn, query_vector: list[float], k: int = 10, filters: dict | None = None,
                  index_mode: str = "auto", ef_search: int = 100, ivf_probes: int = 8,
                  fallback_on_underfill: bool = True, hnsw_iterative: bool = True) -> list[dict]:
    filter_sql, filter_params = _filters(filters)
    vector = vector_literal(query_vector)
    fetch_k = max(k * 4, k)
    with conn.transaction():
        if index_mode == "exact":
            conn.execute("SET LOCAL enable_indexscan = off")
            conn.execute("SET LOCAL enable_bitmapscan = off")
        elif index_mode in {"hnsw", "auto"}:
            conn.execute(f"SET LOCAL hnsw.ef_search = {max(1, int(ef_search))}")
            if filters:
                mode = "strict_order" if hnsw_iterative else "off"
                conn.execute(f"SET LOCAL hnsw.iterative_scan = {mode}")
        elif index_mode == "ivfflat":
            conn.execute(f"SET LOCAL ivfflat.probes = {max(1, int(ivf_probes))}")
            if filters:
                conn.execute("SET LOCAL ivfflat.iterative_scan = relaxed_order")
                conn.execute("SET LOCAL ivfflat.max_probes = 32768")

        cursor = conn.execute(
            f"""SELECT d.cve_id, d.language, d.title, d.source_url, d.cve_year,
                       d.affected_system_label, d.affected_platforms, d.affected_vendors,
                       d.vulnerability_types, c.document_id, c.chunk_id, c.chunk_index,
                       c.content, c.embedding <=> %s::vector AS distance
                FROM chunks c JOIN documents d USING (document_id)
                WHERE {filter_sql}
                ORDER BY c.embedding <=> %s::vector
                LIMIT %s""",
            (vector, *filter_params, vector, fetch_k),
        )
        rows = cursor.fetchall()
        names = [desc.name for desc in cursor.description]
    results = [dict(zip(names, row)) for row in rows]
    unique = _dedupe_documents(results, k)

    underfilled = bool(filters) and len(unique) < k
    if index_mode in {"hnsw", "auto"} and filters and underfilled and fallback_on_underfill:
        # Approximate scans filter after visiting candidates. Run an exact filtered fallback
        # so callers can detect and measure the silent under-fill on this corpus.
        exact = search_vector(conn, query_vector, k, filters, index_mode="exact", fallback_on_underfill=False)
        for row in exact:
            row["hnsw_filter_fallback"] = True
        return exact
    for row in unique:
        row.setdefault("hnsw_filter_fallback", False)
        row["underfilled"] = underfilled
        row["score"] = 1.0 - float(row["distance"])
    return unique


def search_full_text(conn, query: str, k: int = 10, filters: dict | None = None) -> list[dict]:
    filter_sql, filter_params = _filters(filters)
    with conn.transaction():
        cursor = conn.execute(
            f"""WITH q AS (SELECT websearch_to_tsquery('simple', %s) AS tsq)
                SELECT d.cve_id, d.language, d.title, d.source_url, d.cve_year,
                       d.affected_system_label, d.affected_platforms, d.affected_vendors,
                       d.vulnerability_types, c.document_id, c.chunk_id, c.chunk_index,
                       c.content, ts_rank_cd(c.search_vector, q.tsq) AS score
                FROM chunks c JOIN documents d USING (document_id) CROSS JOIN q
                WHERE c.search_vector @@ q.tsq AND {filter_sql}
                ORDER BY score DESC, c.chunk_id
                LIMIT %s""",
            (query, *filter_params, max(k * 4, k)),
        )
        rows = cursor.fetchall()
        names = [desc.name for desc in cursor.description]
    return _dedupe_documents([dict(zip(names, row)) for row in rows], k)


def retrieve(query: str, mode: str = "hybrid", k: int = 5, filters: dict | None = None,
             index_mode: str = "auto", ef_search: int = 100, ivf_probes: int = 8) -> list[dict]:
    if mode not in {"vector", "full_text", "hybrid"}:
        raise ValueError("mode must be vector, full_text, or hybrid")
    identifier = CVE_ID_RE.search(query)
    if identifier:
        with connect() as conn:
            return search_cve_id(conn, identifier.group(1), k, filters)
    query_vector = embed_query(query) if mode in {"vector", "hybrid"} else None
    with connect() as conn:
        if mode == "vector":
            return search_vector(conn, query_vector, k, filters, index_mode, ef_search, ivf_probes)
        if mode == "full_text":
            return search_full_text(conn, query, k, filters)
        vector_hits = search_vector(conn, query_vector, max(3 * k, 10), filters, index_mode, ef_search, ivf_probes)
        text_hits = search_full_text(conn, query, max(3 * k, 10), filters)

    fused = {}
    for rank, row in enumerate(vector_hits, start=1):
        cve = row["cve_id"]
        fused.setdefault(cve, {**row, "rrf_score": 0.0, "vector_rank": None, "text_rank": None})
        fused[cve]["rrf_score"] += 1.0 / (60 + rank)
        fused[cve]["vector_rank"] = rank
    for rank, row in enumerate(text_hits, start=1):
        cve = row["cve_id"]
        fused.setdefault(cve, {**row, "rrf_score": 0.0, "vector_rank": None, "text_rank": None})
        fused[cve]["rrf_score"] += 1.0 / (60 + rank)
        fused[cve]["text_rank"] = rank
    return sorted(fused.values(), key=lambda row: row["rrf_score"], reverse=True)[:k]
