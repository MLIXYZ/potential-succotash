-- RAG tables. Run by `python -m rag init-db` (rag/store.py:init_schema), which
-- connects with search_path=<RAG_DB_SCHEMA>,public, so names here are unqualified
-- and land in the RAG schema. Safe to re-run: everything is IF NOT EXISTS.
-- init_schema rewrites vector(1024) when RAG_EMBED_DIM differs.
-- Reconstructed from the live schema on db.603 (2026-12-02); keep in sync with
-- _REQUIRED_COLUMNS in rag/store.py.

CREATE TABLE IF NOT EXISTS rag_documents (
    id           bigserial   PRIMARY KEY,
    source       text        NOT NULL UNIQUE,        -- file name or page URL
    metadata     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    content_hash text,                               -- sha256 of the ingested text
    embed_model  text        NOT NULL DEFAULT 'Qwen3-Embedding-0.6B-Q8_0',
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rag_chunks (
    id          bigserial PRIMARY KEY,
    document_id bigint    NOT NULL REFERENCES rag_documents (id) ON DELETE CASCADE,
    chunk_index integer   NOT NULL,
    content     text      NOT NULL,
    content_tsv tsvector  GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    embedding   vector(1024),                        -- NULL until embedded
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS rag_chunks_embedding_idx
    ON rag_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS rag_chunks_tsv_idx
    ON rag_chunks USING gin (content_tsv);
