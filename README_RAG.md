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

Run `python scripts/init_db.py` before using an existing database. It migrates the
stored search vectors to a generated column, backfills the language from documents
and recreates the GIN index. Embeddings remain in place.

After the full corpus is ingested:

```powershell
python scripts/benchmark_indexes.py
python scripts/export_lab9.py
```

The benchmark blocks project writes while it measures exact search, builds both
approximate indexes in turn, and leaves the selected index in place. If a
database step fails, the transaction rolls back its index changes. It measures
a fixed, language-stratified sample of 200 stored chunks against exact chunk IDs.
It records vector norms, corpus and sample counts by language, build time, size,
latency, recall, and verified plans in `reports/lab9_index_benchmark.json`.
Table 2 uses the lowest tested query parameter that reaches recall ≥ 0.95.
[pgvector index documentation](https://github.com/pgvector/pgvector#ivfflat)

The same run tests HNSW with the most selective eligible single language, exact-year
or tag filter. It saves the number of matching chunks, the HNSW plan, and the result
counts before and after a remedy when needed. The export verifies the hybrid
candidate constraint and singular/plural matching, and saves the measured evidence
and schema in `output/lab9.zip`. Generating the ZIP requires the local E5 model for
the example questions. The existing `reports/index_benchmark.json` contains the
earlier six-question experiment.

`python scripts/evaluate_baseline.py` requires the proposal or golden-set JSONL
configured by `GOLDEN_SET_PATH`. It forces exact vector search and stores plans
captured in the same sessions as retrieval.

`rag.retrieval.retrieve()` supports `vector`, `full_text`, and reciprocal-rank-fusion `hybrid` modes. Questions containing a CVE identifier use an exact `documents.cve_id` lookup first and are reported separately as lookup controls. Filters are parameterized and support `language`, `cve_year`, `affected_platforms`, `affected_vendors`, `vulnerability_types`, and `affected_system_contains`.

```python
from rag.retrieval import retrieve

hits = retrieve(
    "¿Qué vulnerabilidades afectan a Windows?",
    mode="hybrid",
    filters={"affected_platforms": ["windows"], "cve_year": {"min": 2020, "max": 2025}},
)
```

## Lab 10: golden set and relevance pool

Lab 10 question text and relevance labels must be written and checked manually. The
CSV files are not included until their author has read the source documents.

Create `data/golden_set/questions.csv` with the exact header
`query_id,query,query_language,cross_lingual,filters,source_doc`, and
`data/golden_set/unanswerable.csv` with
`query_id,query,query_language`. The latter contains U1 through U5. Keep questions
in English or Spanish, use CVE IDs as stable source identifiers, and write filters
as JSON in the CSV cell. Do not put document IDs in the question text.

Write your relevance criterion to
`data/golden_set/relevance_criterion.txt` before assigning judgments. The set
should contain about 50 questions, at least 20% cross-lingual and at least 20 with
a metadata filter. Do not use a language-only filter to make a question
cross-lingual.

Run the exact-search pool builder after writing the complete question files:

```powershell
python scripts/pool.py
```

It collects five distinct documents per retrieval mode, expands the chunk request
until it has five documents or exhausts the corpus, adds the source document as
relevant, and keeps previous labels when updating the pool. The judging CSV is
shuffled and omits mode and rank. `pool_runs.csv` and
`reports/lab10_pool_plans.json` preserve retrieval provenance and exact-search
plans separately.

Read each pooled document before entering a 0 or 1 in
`data/golden_set/pool_to_judge.csv`. A chunk excerpt helps locate the answer, and
the document itself is the unit of judgment. Then check the five unanswerable
questions and all three search modes:

```powershell
python scripts/check_unanswerable.py
```

Read each displayed result and mark `manual_review` as `no` only if it does not
answer the question. Set `manual_review_complete` to true only after reviewing
all 15 question and mode entries.

Validate the CSVs and document metadata, export the explicit labels to
`judgments.csv`, and write the composition summary:

```powershell
python scripts/validate_lab10.py --export-judgments
python scripts/export_lab10.py
```

The validator checks stable identifiers, source filters, filter selectivity,
cross-lingual judgments, question counts, manual labels, and CSV headers. Use
`--without-db` only for a preliminary format check. The final export requires
the manual review fields to be complete and all validation checks to pass.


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
