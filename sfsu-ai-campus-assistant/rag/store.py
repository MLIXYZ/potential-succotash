from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Iterable

import numpy as np
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    bindparam,
    column,
    create_engine,
    delete,
    exc,
    func,
    inspect,
    literal_column,
    select,
    table,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, insert
from sqlalchemy.engine import make_url

_metadata = MetaData()

documents = Table(
    "rag_documents",
    _metadata,
    Column("id", BigInteger, primary_key=True),
    Column("source", Text, nullable=False, unique=True),
    Column("metadata", JSONB, nullable=False),
    Column("content_hash", Text),
    Column("embed_model", Text, nullable=False),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
)

chunks = Table(
    "rag_chunks",
    _metadata,
    Column("id", BigInteger, primary_key=True),
    Column("document_id", BigInteger, ForeignKey("rag_documents.id"), nullable=False),
    Column("chunk_index", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("content_tsv", TSVECTOR),
    Column("embedding", Vector()),
)

building_coordinates = Table(
    "building_coordinates",
    _metadata,
    Column("name", Text, primary_key=True),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("osm_ref", Text),
)

_pg_extension = table("pg_extension", column("extname"), column("extversion"))
_pg_attribute = table("pg_attribute", column("attrelid"), column("attname"), column("atttypmod"))

_RRF_K = 60
_ENGLISH = literal_column("'english'::regconfig")


def _engine(
    dsn: str, schema: str, pool_size: int = 4, connect_timeout: int | None = None
) -> Engine:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", schema):
        raise ValueError(f"invalid RAG_DB_SCHEMA: {schema!r}")
    connect_args: dict[str, Any] = {"options": f"-c search_path={schema},public"}
    if connect_timeout:
        connect_args["connect_timeout"] = connect_timeout
    url = make_url(dsn).set(drivername="postgresql+psycopg")
    return create_engine(url, pool_size=pool_size, pool_pre_ping=True, connect_args=connect_args)


def _parse_row(content: str) -> dict[str, Any] | None:
    try:
        data = json.loads(content)
    except ValueError:
        return None
    row = data.get("row") if isinstance(data, dict) else None
    return row if isinstance(row, dict) else None


_ROOM_CODE = re.compile(r"^([A-Z]{2,6})[ -]?\d")
_ROOM_FIELDS = ("room", "office_room", "location")


def aliases_from_rows(rows: Iterable[dict[str, Any]]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    votes: dict[str, Counter[str]] = {}
    for row in rows:
        name = row.get("building_name")
        if not isinstance(name, str) or not name:
            continue
        alias = row.get("abbreviation_or_alias")
        if isinstance(alias, str) and alias.strip():
            aliases.setdefault(alias.strip(), name)
        for field_name in _ROOM_FIELDS:
            value = row.get(field_name)
            match = _ROOM_CODE.match(value) if isinstance(value, str) else None
            if match:
                votes.setdefault(match.group(1), Counter())[name] += 1
    for code, counts in votes.items():
        aliases.setdefault(code, counts.most_common(1)[0][0])
    return aliases


def render_text(content: str, skip: frozenset[str] = frozenset()) -> str:
    row = _parse_row(content)
    if row is None:
        return content
    return "\n".join(
        f"{key.replace('_', ' ')}: {value}"
        for key, value in row.items()
        if key not in skip and value not in (None, "")
    )


@dataclass
class Chunk:
    content: str
    source: str
    chunk_index: int
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    @cached_property
    def row(self) -> dict[str, Any] | None:
        return _parse_row(self.content)

    @property
    def title(self) -> str:
        row = self.row or {}
        return (self.metadata.get("title") or row.get("source_title")
                or self.metadata.get("dataset") or self.source)

    @property
    def url(self) -> str:
        return (self.row or {}).get("source_url") or self.source

    @property
    def text(self) -> str:
        return render_text(self.content)


_REQUIRED_COLUMNS = {t.name: {c.name for c in t.columns} for t in (documents, chunks)}
_REQUIRED_PRIVILEGES = {
    "rag_documents": ("SELECT", "INSERT", "UPDATE", "DELETE"),
    "rag_chunks": ("SELECT", "INSERT", "UPDATE", "DELETE"),
}


def check_db(dsn: str, dim: int, schema: str = "rag") -> tuple[list[str], list[str], list[str]]:
    ok: list[str] = []
    warnings: list[str] = []
    problems: list[str] = []
    engine = _engine(dsn, schema, pool_size=1, connect_timeout=5)
    try:
        conn = engine.connect()
    except exc.OperationalError as err:
        engine.dispose()
        return ok, warnings, [f"cannot connect with DATABASE_URL: {str(err.orig).strip()}"]

    def scalar(fn):
        return conn.execute(select(fn)).scalar()

    with conn:
        user, database = conn.execute(select(func.current_user(), func.current_database())).one()
        ok.append(f"connected as {user} to {database}")
        inspector = inspect(conn)

        if schema not in inspector.get_schema_names():
            problems.append(f"schema {schema!r} does not exist")
            return ok, warnings, problems
        if not scalar(func.has_schema_privilege(schema, "USAGE")):
            problems.append(f"{user} lacks USAGE on schema {schema}")
            return ok, warnings, problems
        ok.append(f"schema {schema}")

        strays = [t for t in _REQUIRED_COLUMNS if inspector.has_table(t, schema="public")]
        if strays and schema != "public":
            problems.append(f"stray tables in public: {', '.join(strays)} (drop them; "
                            f"they belong in {schema})")

        version_str = conn.execute(
            select(_pg_extension.c.extversion).where(_pg_extension.c.extname == "vector")
        ).scalar()
        if not version_str:
            problems.append("pgvector extension not enabled in this database")
            return ok, warnings, problems
        version = tuple(int(p) for p in version_str.split(".")[:2] if p.isdigit())
        if version < (0, 5):
            problems.append(f"pgvector {version_str} is too old (need >= 0.5.0 for HNSW)")
        else:
            ok.append(f"pgvector {version_str}")

        for name, required in _REQUIRED_COLUMNS.items():
            qualified = f"{schema}.{name}"
            if not inspector.has_table(name, schema=schema):
                problems.append(f"table {qualified} missing")
                continue
            cols = {c["name"] for c in inspector.get_columns(name, schema=schema)}
            if missing := required - cols:
                problems.append(f"{qualified} lacks columns {sorted(missing)} (old schema)")
            denied = [p for p in _REQUIRED_PRIVILEGES[name]
                      if not scalar(func.has_table_privilege(qualified, p))]
            if denied:
                problems.append(f"{user} lacks {', '.join(denied)} on {qualified}")
            if not missing and not denied:
                ok.append(f"{qualified} schema + privileges")

        for seq in ("rag_documents_id_seq", "rag_chunks_id_seq"):
            qualified = f"{schema}.{seq}"
            if scalar(func.to_regclass(qualified)) and not scalar(
                func.has_sequence_privilege(qualified, "USAGE")
            ):
                problems.append(f"{user} lacks USAGE on sequence {qualified}")

        typmod = conn.execute(
            select(_pg_attribute.c.atttypmod).where(
                _pg_attribute.c.attrelid == func.to_regclass(f"{schema}.rag_chunks"),
                _pg_attribute.c.attname == "embedding",
            )
        ).scalar()
        if typmod is not None and typmod != dim:
            problems.append(f"rag_chunks.embedding is vector({typmod}) but RAG_EMBED_DIM={dim}")

        if not problems:
            n_docs, n_chunks, n_missing = conn.execute(select(
                select(func.count()).select_from(documents).scalar_subquery(),
                select(func.count()).select_from(chunks).scalar_subquery(),
                select(func.count()).select_from(chunks)
                .where(chunks.c.embedding.is_(None)).scalar_subquery(),
            )).one()
            ok.append(f"{n_docs} documents, {n_chunks} chunks loaded")
            if n_missing:
                warnings.append(f"{n_missing} of {n_chunks} chunks have no embedding (keyword "
                                "search only): run `python -m rag embed-missing`")
    engine.dispose()
    return ok, warnings, problems


def _hybrid_search(query_vec: np.ndarray, query_text: str, k: int):
    pool = max(k * 4, 20)
    distance = chunks.c.embedding.cosine_distance(query_vec)
    tsquery = func.websearch_to_tsquery(_ENGLISH, query_text)
    keyword_rank = func.ts_rank_cd(chunks.c.content_tsv, tsquery)

    semantic = (
        select(chunks.c.id, func.row_number().over(order_by=distance).label("rank"))
        .where(chunks.c.embedding.is_not(None))
        .order_by(distance)
        .limit(pool)
        .cte("semantic")
    )
    keyword = (
        select(chunks.c.id, func.row_number().over(order_by=keyword_rank.desc()).label("rank"))
        .where(chunks.c.content_tsv.op("@@")(tsquery))
        .order_by(keyword_rank.desc())
        .limit(pool)
        .cte("keyword")
    )
    fused = (
        select(
            func.coalesce(semantic.c.id, keyword.c.id).label("id"),
            (
                func.coalesce(1.0 / (_RRF_K + semantic.c.rank), 0)
                + func.coalesce(1.0 / (_RRF_K + keyword.c.rank), 0)
            ).label("rrf"),
        )
        .select_from(semantic.join(keyword, keyword.c.id == semantic.c.id, full=True))
        .cte("fused")
    )
    return (
        select(
            chunks.c.content,
            documents.c.source,
            chunks.c.chunk_index,
            func.coalesce(1 - distance, 0).label("score"),
            documents.c.metadata,
        )
        .select_from(
            fused.join(chunks, chunks.c.id == fused.c.id)
            .join(documents, documents.c.id == chunks.c.document_id)
        )
        .order_by(fused.c.rrf.desc())
        .limit(k)
    )


class Store:
    def __init__(self, dsn: str, schema: str = "rag", max_size: int = 4) -> None:
        self._engine = _engine(dsn, schema, pool_size=max_size)

    def get_fingerprint(self, source: str) -> tuple[str | None, str] | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                select(documents.c.content_hash, documents.c.embed_model)
                .where(documents.c.source == source)
            ).first()
        return (row[0], row[1]) if row else None

    def upsert_document(
        self,
        source: str,
        metadata: dict[str, Any],
        content_hash: str,
        embed_model: str,
        texts: list[str],
        embeddings: list[np.ndarray],
    ) -> int:
        stmt = insert(documents).values(
            source=source, metadata=metadata, content_hash=content_hash, embed_model=embed_model
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[documents.c.source],
            set_={
                "metadata": stmt.excluded.metadata,
                "content_hash": stmt.excluded.content_hash,
                "embed_model": stmt.excluded.embed_model,
                "updated_at": func.now(),
            },
        ).returning(documents.c.id)
        with self._engine.begin() as conn:
            doc_id = conn.execute(stmt).scalar_one()
            conn.execute(delete(chunks).where(chunks.c.document_id == doc_id))
            if texts:
                conn.execute(insert(chunks), [
                    {"document_id": doc_id, "chunk_index": i, "content": c, "embedding": e}
                    for i, (c, e) in enumerate(zip(texts, embeddings))
                ])
        return len(texts)

    def count_missing(self) -> int:
        with self._engine.connect() as conn:
            return conn.execute(
                select(func.count()).select_from(chunks).where(chunks.c.embedding.is_(None))
            ).scalar_one()

    def fetch_missing(self, limit: int) -> list[tuple[int, str]]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(chunks.c.id, chunks.c.content)
                .where(chunks.c.embedding.is_(None))
                .order_by(chunks.c.id)
                .limit(limit)
            ).all()
        return [(r[0], r[1]) for r in rows]

    def set_embeddings(self, rows: list[tuple[int, np.ndarray]]) -> None:
        if not rows:
            return
        stmt = (
            update(chunks)
            .where(chunks.c.id == bindparam("chunk_id"))
            .values(embedding=bindparam("vec"))
        )
        with self._engine.begin() as conn:
            conn.execute(stmt, [{"chunk_id": cid, "vec": vec} for cid, vec in rows])

    def building_coordinates(self) -> dict[str, tuple[float, float]]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(
                    building_coordinates.c.name,
                    building_coordinates.c.lat,
                    building_coordinates.c.lon,
                )
            ).all()
        return {r[0]: (r[1], r[2]) for r in rows}

    def building_aliases(self) -> dict[str, str]:
        with self._engine.connect() as conn:
            contents = conn.execute(
                select(chunks.c.content)
                .where(chunks.c.content.like('%"building_name"%'))
                .order_by(chunks.c.id)
            ).scalars().all()
        return aliases_from_rows(_parse_row(content) or {} for content in contents)

    def add_building_coordinates(self, rows: list[dict[str, Any]]) -> int:
        with self._engine.begin() as conn:
            existing = set(conn.execute(select(building_coordinates.c.name)).scalars())
            new = [row for row in rows if row["name"] not in existing]
            if new:
                conn.execute(building_coordinates.insert(), new)
        return len(new)

    def delete_document(self, source: str) -> bool:
        with self._engine.begin() as conn:
            result = conn.execute(delete(documents).where(documents.c.source == source))
        return result.rowcount > 0

    def search(self, query_vec: np.ndarray, query_text: str, k: int) -> list[Chunk]:
        with self._engine.connect() as conn:
            rows = conn.execute(_hybrid_search(query_vec, query_text, k)).all()
        return [
            Chunk(content=r[0], source=r[1], chunk_index=r[2], score=float(r[3]),
                  metadata=r[4] or {})
            for r in rows
        ]

    def close(self) -> None:
        self._engine.dispose()
