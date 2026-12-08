CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS cybersecurity_rag;
SET search_path TO cybersecurity_rag, public;

CREATE TABLE IF NOT EXISTS pipeline_configs (
    model_name TEXT PRIMARY KEY,
    dimension INTEGER NOT NULL,
    chunk_tokens INTEGER NOT NULL,
    token_budget INTEGER NOT NULL,
    passage_prefix TEXT NOT NULL,
    chunk_strategy TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS documents (
    document_id BIGSERIAL PRIMARY KEY,
    cve_id TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL CHECK (language IN ('en', 'es')),
    title TEXT,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    cve_year INTEGER,
    affected_system_label TEXT,
    affected_platforms TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    affected_vendors TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    vulnerability_types TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    content TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    metadata_sha256 TEXT NOT NULL,
    embedding_profile TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en', 'es')),
    search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector(
            CASE language WHEN 'es' THEN 'pg_catalog.spanish'::regconfig
                          ELSE 'pg_catalog.english'::regconfig END, content
        )) STORED NOT NULL,
    embedding VECTOR(768) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, chunk_index)
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id BIGSERIAL PRIMARY KEY,
    source_path TEXT NOT NULL,
    model_name TEXT NOT NULL,
    chunk_strategy TEXT NOT NULL,
    chunk_tokens INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    documents_seen INTEGER NOT NULL DEFAULT 0,
    documents_embedded INTEGER NOT NULL DEFAULT 0,
    documents_skipped INTEGER NOT NULL DEFAULT 0,
    chunks_written INTEGER NOT NULL DEFAULT 0,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS documents_language_idx ON documents(language);
CREATE INDEX IF NOT EXISTS documents_year_idx ON documents(cve_year);
CREATE INDEX IF NOT EXISTS documents_platforms_gin_idx ON documents USING GIN(affected_platforms);
CREATE INDEX IF NOT EXISTS documents_vendors_gin_idx ON documents USING GIN(affected_vendors);
CREATE INDEX IF NOT EXISTS documents_vuln_types_gin_idx ON documents USING GIN(vulnerability_types);
CREATE INDEX IF NOT EXISTS chunks_document_idx ON chunks(document_id);
-- Upgrade chunks written before language-specific full-text search.
DO $migration$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'cybersecurity_rag' AND table_name = 'chunks'
          AND column_name = 'search_vector' AND is_generated = 'NEVER'
    ) THEN
        ALTER TABLE chunks ADD COLUMN language TEXT CHECK (language IN ('en', 'es'));
        UPDATE chunks c SET language = d.language
        FROM documents d WHERE d.document_id = c.document_id;
        ALTER TABLE chunks ALTER COLUMN language SET NOT NULL;
        ALTER TABLE chunks DROP COLUMN search_vector;
        ALTER TABLE chunks ADD COLUMN search_vector TSVECTOR
            GENERATED ALWAYS AS (to_tsvector(
            CASE language WHEN 'es' THEN 'pg_catalog.spanish'::regconfig
                          ELSE 'pg_catalog.english'::regconfig END, content
        )) STORED NOT NULL;
    END IF;
END;
$migration$;

CREATE INDEX IF NOT EXISTS chunks_search_gin_idx ON chunks USING GIN(search_vector);
