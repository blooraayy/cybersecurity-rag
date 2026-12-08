from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path

from sentence_transformers import SentenceTransformer

from .chunking import split_document
from .config import PROJECT_ROOT, corpus_path, setting
from .db import connect, vector_literal


CVE_YEAR = re.compile(r"^CVE-(\d{4})-", re.I)


def document_year(cve_id: str) -> int | None:
    match = CVE_YEAR.match(cve_id)
    return int(match.group(1)) if match else None


def digest(value) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_model(model_name: str) -> SentenceTransformer:
    return SentenceTransformer(model_name, trust_remote_code=False)


def ingest() -> dict:
    source = corpus_path()
    if not source.exists():
        raise FileNotFoundError(f"Enriched corpus not found: {source}. Run scripts/enrich_metadata.py first.")

    model_name = setting("MODEL_NAME", "intfloat/multilingual-e5-base")
    chunk_tokens = int(setting("CHUNK_TOKENS", "256"))
    strategy = setting("CHUNK_STRATEGY", "tokens_256")
    passage_prefix = setting("PASSAGE_PREFIX", "passage: ")
    batch_docs = int(setting("INGEST_DOC_BATCH", "64"))
    batch_size = int(setting("EMBED_BATCH_SIZE", "32"))

    model = load_model(model_name)
    dimension = model.get_embedding_dimension()
    max_seq = model.max_seq_length
    if dimension != 768:
        raise RuntimeError(f"The database schema expects 768 dimensions, but {model_name} has {dimension}.")
    if max_seq < 512:
        raise RuntimeError(f"Model maximum length is {max_seq}; the project requires at least 512 tokens.")
    tokenizer = model.tokenizer
    prefix_overhead = len(tokenizer(passage_prefix)["input_ids"])
    token_budget = chunk_tokens - prefix_overhead
    if token_budget <= 0:
        raise RuntimeError("Passage prefix leaves no room for text tokens.")

    profile = f"{model_name}|{dimension}|{chunk_tokens}|{token_budget}|{passage_prefix}|{strategy}"
    profile_hash = hashlib.sha256(profile.encode("utf-8")).hexdigest()
    started = time.perf_counter()
    stats = Counter()

    conn = connect()
    try:
        with conn.transaction():
            conn.execute(
                """UPDATE ingestion_runs
                   SET status='failed', error_message='Previous ingestion process exited before completion.', finished_at=now()
                   WHERE status='running'"""
            )
            conn.execute(
                """INSERT INTO pipeline_configs
                   (model_name, dimension, chunk_tokens, token_budget, passage_prefix, chunk_strategy)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (model_name) DO UPDATE SET
                     dimension = EXCLUDED.dimension,
                     chunk_tokens = EXCLUDED.chunk_tokens,
                     token_budget = EXCLUDED.token_budget,
                     passage_prefix = EXCLUDED.passage_prefix,
                     chunk_strategy = EXCLUDED.chunk_strategy,
                     updated_at = now()""",
                (model_name, dimension, chunk_tokens, token_budget, passage_prefix, strategy),
            )
            run_id = conn.execute(
                """INSERT INTO ingestion_runs
                   (source_path, model_name, chunk_strategy, chunk_tokens, status)
                   VALUES (%s, %s, %s, %s, 'running') RETURNING run_id""",
                (str(source.resolve()), model_name, strategy, chunk_tokens),
            ).fetchone()[0]

        batch = []
        for line in source.open(encoding="utf-8"):
            if not line.strip():
                continue
            batch.append(json.loads(line))
            if len(batch) >= batch_docs:
                _ingest_batch(conn, batch, model, tokenizer, token_budget, strategy, passage_prefix, profile_hash, batch_size, stats)
                batch = []
                print(f"progress: seen={stats['documents_seen']:,} embedded={stats['documents_embedded']:,} skipped={stats['documents_skipped']:,} chunks={stats['chunks_written']:,}")
        if batch:
            _ingest_batch(conn, batch, model, tokenizer, token_budget, strategy, passage_prefix, profile_hash, batch_size, stats)

        with conn.transaction():
            conn.execute(
                """UPDATE ingestion_runs SET status='completed', documents_seen=%s,
                     documents_embedded=%s, documents_skipped=%s, chunks_written=%s,
                     finished_at=now() WHERE run_id=%s""",
                (stats["documents_seen"], stats["documents_embedded"], stats["documents_skipped"], stats["chunks_written"], run_id),
            )
    except Exception as exc:
        try:
            with conn.transaction():
                conn.execute(
                    "UPDATE ingestion_runs SET status='failed', error_message=%s, finished_at=now() WHERE run_id=%s",
                    (str(exc)[:2000], run_id),
                )
        except Exception:
            pass
        raise
    finally:
        conn.close()

    result = {
        "run_id": run_id,
        "source": str(source),
        "model": model_name,
        "dimension": dimension,
        "max_seq_length": max_seq,
        "chunk_tokens": chunk_tokens,
        "text_token_budget": token_budget,
        "strategy": strategy,
        **dict(stats),
        "elapsed_seconds": round(time.perf_counter() - started, 2),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def _ingest_batch(conn, records, model, tokenizer, token_budget, strategy, passage_prefix, profile_hash, embed_batch_size, stats):
    prepared = []
    cve_ids = []
    for raw in records:
        cve_id = str(raw.get("cve_id") or "").strip().upper()
        text = str(raw.get("text") or "").strip()
        if not cve_id or not text:
            raise ValueError("Each corpus row needs nonempty cve_id and text.")
        metadata = {
            "language": raw.get("language"),
            "title": raw.get("title"),
            "source_name": raw.get("source_name", "INCIBE / NVD"),
            "source_url": raw.get("source_url", ""),
            "cve_year": document_year(cve_id),
            "affected_system_label": raw.get("affected_system_label"),
            "affected_platforms": raw.get("affected_platforms", []),
            "affected_vendors": raw.get("affected_vendors", []),
            "vulnerability_types": raw.get("vulnerability_types", []),
        }
        if metadata["language"] not in {"en", "es"}:
            raise ValueError(f"Unsupported language for {cve_id}: {metadata['language']!r}")
        prepared.append({"cve_id": cve_id, "text": text, "metadata": metadata, "source_sha": hashlib.sha256(text.encode("utf-8")).hexdigest(), "meta_sha": digest(metadata)})
        cve_ids.append(cve_id)

    with conn.transaction():
        existing_rows = conn.execute(
            """SELECT d.cve_id, d.source_sha256, d.embedding_profile, count(c.chunk_id)
               FROM documents d LEFT JOIN chunks c USING (document_id)
               WHERE d.cve_id = ANY(%s) GROUP BY d.cve_id, d.source_sha256, d.embedding_profile""",
            (cve_ids,),
        ).fetchall()
    existing = {row[0]: (row[1], row[2], row[3]) for row in existing_rows}

    to_embed = []
    for record in prepared:
        prior = existing.get(record["cve_id"])
        changed = prior is None or prior[0] != record["source_sha"] or prior[1] != profile_hash or prior[2] == 0
        record["needs_embedding"] = changed
        if changed:
            record["chunks"] = split_document(record["text"], tokenizer, token_budget, strategy)
            for chunk_index, chunk in enumerate(record["chunks"]):
                to_embed.append((record, chunk_index, chunk))

    vectors = []
    for start in range(0, len(to_embed), embed_batch_size * 4):
        group = to_embed[start:start + embed_batch_size * 4]
        encoded = model.encode(
            [passage_prefix + chunk for _, _, chunk in group],
            batch_size=embed_batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        vectors.extend(vector_literal(vector) for vector in encoded)

    with conn.transaction():
        document_ids = {}
        for record in prepared:
            meta = record["metadata"]
            row = conn.execute(
                """INSERT INTO documents
                   (cve_id, language, title, source_name, source_url, cve_year,
                    affected_system_label, affected_platforms, affected_vendors,
                    vulnerability_types, content, source_sha256, metadata_sha256, embedding_profile)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (cve_id) DO UPDATE SET
                     language=EXCLUDED.language, title=EXCLUDED.title, source_name=EXCLUDED.source_name,
                     source_url=EXCLUDED.source_url, cve_year=EXCLUDED.cve_year,
                     affected_system_label=EXCLUDED.affected_system_label,
                     affected_platforms=EXCLUDED.affected_platforms,
                     affected_vendors=EXCLUDED.affected_vendors,
                     vulnerability_types=EXCLUDED.vulnerability_types,
                     content=EXCLUDED.content, source_sha256=EXCLUDED.source_sha256,
                     metadata_sha256=EXCLUDED.metadata_sha256, embedding_profile=EXCLUDED.embedding_profile,
                     updated_at=now()
                   RETURNING document_id""",
                (record["cve_id"], meta["language"], meta["title"], meta["source_name"], meta["source_url"], meta["cve_year"], meta["affected_system_label"], meta["affected_platforms"], meta["affected_vendors"], meta["vulnerability_types"], record["text"], record["source_sha"], record["meta_sha"], profile_hash),
            ).fetchone()
            document_ids[record["cve_id"]] = row[0]
            if record["needs_embedding"]:
                conn.execute("DELETE FROM chunks WHERE document_id=%s", (row[0],))
            else:
                conn.execute(
                    "UPDATE chunks SET language=%s WHERE document_id=%s AND language <> %s",
                    (meta["language"], row[0], meta["language"]),
                )

        chunk_rows = []
        for ((record, chunk_index, chunk), vector) in zip(to_embed, vectors):
            chunk_rows.append((document_ids[record["cve_id"]], chunk_index, chunk, record["metadata"]["language"], vector))
        if chunk_rows:
            conn.cursor().executemany(
                """INSERT INTO chunks (document_id, chunk_index, content, language, embedding)
                   VALUES (%s, %s, %s, %s, %s::vector)""",
                chunk_rows,
            )

    stats["documents_seen"] += len(prepared)
    stats["documents_embedded"] += sum(record["needs_embedding"] for record in prepared)
    stats["documents_skipped"] += sum(not record["needs_embedding"] for record in prepared)
    stats["chunks_written"] += len(chunk_rows)
