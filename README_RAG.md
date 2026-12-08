# RAG implementation

This implementation uses the existing `bdav-pg` PostgreSQL 17 / pgvector container. It creates a separate `cybersecurity_rag` schema and does not drop or truncate other schemas.

## 1. Environment

Install the dependencies in the course `bdav` environment:

```powershell
pip install -r requirements-rag.txt
```

Set `DATABASE_URL` to the connection string used for the local `bdav-pg` container, for example:

```powershell
$env:DATABASE_URL = "postgresql://<user>:<password>@127.0.0.1:5432/<database>"
```

The default model is `intfloat/multilingual-e5-base`; its query and passage prefixes are `query: ` and `passage: `. The embedding dimension is checked against the database schema (768). No `trust_remote_code=True` is used.

## 2. Enrich and ingest

The source JSON has no structured vendor/product/CPE fields. `scripts/enrich_metadata.py` joins the 50,000 selected CVEs back to INCIBE's `translationTitle` and derives:

- `affected_system_label`: the source title describing the affected system (left null if absent);
- `affected_platforms`: normalized platform tags such as `windows`, `linux`, `android`, `ios`, and `macos` matched only from that title;
- `affected_vendors`: a documented, intentionally incomplete vendor vocabulary matched from that title;
- `vulnerability_types`: bilingual phrase rules over the vulnerability description.

This preserves `cve_id`, `title`, `source_name`, and `source_url` as identity/display/provenance fields instead of counting them as useful filters. ### PostgreSQL schema

- `documents`: one row per CVE, with source text, language, year, provenance, affected-system label, normalized platform/vendor tags, and vulnerability-type tags. `cve_id` is unique.
- `chunks`: one or more text segments per document, each with a 768-dimensional embedding and a PostgreSQL `tsvector` for full-text search. `(document_id, chunk_index)` is unique.
- `pipeline_configs`: the active model and chunking profile used to create embeddings.
- `ingestion_runs`: run status, source path, document/chunk counts, timing, and any error message.

B-tree indexes cover language and CVE year; GIN indexes cover platform, vendor, vulnerability-type, and full-text filters. The vector benchmark creates the IVFFlat and HNSW indexes against the loaded chunk count and measures them against exact search.
Review `reports/metadata_enrichment.json` and manually check a sample of the derived tags before relying on them in the final evaluation.

```powershell
python scripts/enrich_metadata.py
python scripts/init_db.py
python scripts/ingest_corpus.py
```

Baseline chunking uses 256-token chunks, including the E5 passage prefix and special tokens (252 text tokens with the current model). Each document is unique on `cve_id`; chunks are unique by `(document_id, chunk_index)`. Re-running ingestion skips documents whose text, model profile, and chunks are unchanged; metadata changes update the row without adding duplicate chunks. A changed text or chunk profile replaces only that document's chunks in a transaction.

The ingestion run records the model, dimension, chunk size, prefix, strategy, counts, and timings. It logs progress and writes an audit row to `ingestion_runs`.

## 3. Index and retrieval measurements

The schema starts without a vector index, so exact vector search is the reference. After ingestion:

```powershell
python scripts/benchmark_indexes.py
python scripts/evaluate_baseline.py
```

The benchmark recomputes IVFFlat `lists` from the actual chunk count (`rows / 1000` up to one million), tests several `probes`, and tests HNSW `ef_search` settings with `m=16`, `ef_construction=64`. It reports recall@10 against exact results, latency after warm-up, index size, and the fastest IVFFlat/HNSW settings at their highest common observed recall. The report's scores are provisional until the final golden set is frozen.

Filtered HNSW searches use pgvector iterative scans. The benchmark compares scans with iteration disabled and enabled. Normal retrieval detects underfilled filtered results and falls back to exact filtered vector search, marking the result with `hnsw_filter_fallback` so the silent-filter problem is measurable.

`rag.retrieval.retrieve()` supports `vector`, `full_text`, and reciprocal-rank-fusion `hybrid` modes. Questions containing a CVE identifier use an exact `documents.cve_id` lookup first and are reported separately as lookup controls. Filters are parameterized and support `language`, `cve_year`, `affected_platforms`, `affected_vendors`, `vulnerability_types`, and `affected_system_contains`.

```python
from rag.retrieval import retrieve

hits = retrieve(
    "¿Qué vulnerabilidades afectan a Windows?",
    mode="hybrid",
    filters={"affected_platforms": ["windows"], "cve_year": {"min": 2020, "max": 2025}},
)
```

## 4. Alternative chunking and the golden set

The tokenizer audit found 48,701/50,000 documents (97.4%) fit in one baseline chunk. The alternative experiment is therefore sentence-window chunking (two sentences with one sentence of overlap), with any window over the model token budget split further to respect the model limit. To compare it, save the frozen-set baseline report, then set `CHUNK_STRATEGY=sentence_windows_2_overlap_1` and rerun ingestion and evaluation. The ingestion profile changes, so only the project's chunks are replaced; database rows remain idempotent.

Before freezing the final set, use:

```powershell
python scripts/validate_golden_set.py
```

The validator flags CVE IDs written directly in question text. Such questions are valid lookup controls, but should be a small, separately reported subset so they do not dominate semantic retrieval scores. The final set should have about 50 questions, at least 10 cross-lingual questions, and at least 20 questions with a meaningful metadata filter.

## 5. Answer generation and citation check

Set an installed Ollama model and start the local Ollama server:

```powershell
$env:OLLAMA_MODEL = "<installed-model-name>"
python scripts/check_answers.py
```

`rag.answer.answer()` cites CVE IDs present in the retrieved context and returns the source URLs. The checker verifies that cited CVE IDs occur in the retrieved context and writes `reports/citation_checks.json`. This mechanical check does not replace human review that the cited record supports the particular claim.

## Evaluation caveats

The current six proposal questions are only a seed set. Q1 and Q2 include CVE IDs, and the full set still needs document pooling and manual relevance judgments. Treat results from those six as smoke measurements, not final evidence. Keep cross-lingual and meaningfully filtered results separate in the report.
