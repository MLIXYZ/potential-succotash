from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

from .config import Settings
from .embedder import Embedder
from .pipeline import RAG
from .store import Store, check_db

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".rst"}


def _iter_files(paths: list[str]):
    for p in map(Path, paths):
        if p.is_dir():
            yield from sorted(f for f in p.rglob("*") if f.suffix.lower() in TEXT_SUFFIXES)
        else:
            yield p


def _json_datasets(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    datasets = {}
    for name, rows in data.items():
        if name == "not_found" or not isinstance(rows, list):
            continue
        chunks = [
            json.dumps({"row": row}, ensure_ascii=False)
            for row in rows
            if isinstance(row, dict) and row.get("source_url")
        ]
        if chunks:
            datasets[name] = chunks
    return datasets


def _json_coordinates(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    pins = {}
    for row in data.get("buildings") or []:
        name = row.get("building_name")
        if name and row.get("lat") is not None and row.get("lon") is not None:
            pins.setdefault(name, {
                "name": name, "lat": row["lat"], "lon": row["lon"], "osm_ref": row.get("osm_ref"),
            })
    return list(pins.values())


def _import_json(path: Path, prefix: str, only: list[str] | None, force: bool) -> None:
    settings = Settings.from_env()
    store = Store(settings.database_url, settings.db_schema)
    try:
        for name, chunks in _json_datasets(path).items():
            if only and name not in only:
                continue
            source = f"{prefix}:{name}"
            content_hash = hashlib.sha256("\n".join(chunks).encode("utf-8")).hexdigest()
            fingerprint = (content_hash, settings.embed_model_name)
            if not force and store.get_fingerprint(source) == fingerprint:
                print(f"{source}: unchanged, skipped")
                continue
            n = store.upsert_document(
                source,
                {"dataset": name.replace("_", " ")},
                content_hash,
                settings.embed_model_name,
                chunks,
                [None] * len(chunks),
            )
            print(f"{source}: {n} rows")
        pins = _json_coordinates(path)
        if pins and (not only or "buildings" in only):
            try:
                added = store.add_building_coordinates(pins)
                print(f"building_coordinates: {added} new of {len(pins)} (existing pins kept)")
            except Exception as exc:
                print(f"building_coordinates: not written ({type(exc).__name__}: {exc})")
    finally:
        store.close()
    print("now run: python -m rag embed-missing")


def main() -> None:
    parser = argparse.ArgumentParser(prog="rag")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-db", help="verify connection, pgvector, schema and privileges")
    sub.add_parser("warmup", help="download/load the embedding model and embed a test string")
    ingest = sub.add_parser("ingest", help="ingest .txt/.md files or directories")
    ingest.add_argument("paths", nargs="+")
    ingest.add_argument("--source", help="single file only: source to store, e.g. the page URL")
    ingest.add_argument("--title", help="single file only: display title")
    ingest.add_argument("--force", action="store_true", help="re-embed even if unchanged")
    imp = sub.add_parser("import-json", help="load a collected JSON file as row chunks")
    imp.add_argument("path")
    imp.add_argument("--prefix", default="sfsu_collected", help="document source prefix")
    imp.add_argument("--only", nargs="+", help="dataset names to load, e.g. departments")
    imp.add_argument("--force", action="store_true", help="reload even if unchanged")
    search = sub.add_parser("search", help="test retrieval")
    search.add_argument("question")
    search.add_argument("-k", type=int, default=5)
    embed = sub.add_parser("embed-missing", help="fill NULL embeddings (e.g. after a SQL seed)")
    embed.add_argument("--batch", type=int, default=32)
    delete = sub.add_parser("delete", help="remove a document by source")
    delete.add_argument("source")
    args = parser.parse_args()
    load_dotenv(find_dotenv(usecwd=True))

    if args.cmd == "ingest" and (args.source or args.title):
        files = list(_iter_files(args.paths))
        if len(files) != 1:
            parser.error("--source/--title need exactly one file")

    if args.cmd == "check-db":
        settings = Settings.from_env()
        ok, warnings, problems = check_db(
            settings.database_url, settings.embed_dim, settings.db_schema
        )
        for msg in ok:
            print(f"  OK    {msg}")
        for msg in warnings:
            print(f"  WARN  {msg}")
        for msg in problems:
            print(f"  FAIL  {msg}")
        print("DB ready" if not problems else "DB NOT ready (see DEPLOYMENT.md)")
        sys.exit(1 if problems else 0)

    if args.cmd == "warmup":
        settings = Settings.from_env()
        start = time.perf_counter()
        embedder = Embedder(settings)
        loaded = time.perf_counter()
        vec = embedder.embed_query("Where is the library?")
        done = time.perf_counter()
        embedder.close()
        print(f"model loaded in {loaded - start:.1f}s, query embedded in "
              f"{(done - loaded) * 1000:.0f}ms, dim={len(vec)}")
        return

    if args.cmd == "import-json":
        _import_json(Path(args.path), args.prefix, args.only, args.force)
        return

    rag = RAG.from_env()
    try:
        if args.cmd == "ingest":
            meta = {"title": args.title} if args.title else None
            for f in _iter_files(args.paths):
                n = rag.ingest_file(f, source=args.source, metadata=meta, force=args.force)
                print(f"{f}: " + ("unchanged, skipped" if n is None else f"{n} chunks"))
        elif args.cmd == "search":
            for c in rag.retrieve(args.question, args.k):
                preview = c.text[:200].replace("\n", " | ")
                print(f"[{c.score:.3f}] {c.title} <{c.url}>: {preview}")
        elif args.cmd == "embed-missing":
            start = time.perf_counter()

            def progress(done: int, total: int) -> None:
                rate = done / max(time.perf_counter() - start, 1e-6)
                print(f"\r  {done}/{total} chunks embedded ({rate:.1f}/s)", end="", flush=True)

            n = rag.embed_missing(args.batch, progress)
            print(f"\n{n} chunks embedded" if n else "nothing to embed")
        elif args.cmd == "delete":
            print("deleted" if rag.delete(args.source) else "not found")
    finally:
        rag.close()


if __name__ == "__main__":
    main()
