"""Run evaluation/questions.csv against a running backend and save the results.

    cd sfsu-ai-campus-assistant
    backend/.venv/bin/python evaluation/run_eval.py                 # local backend
    backend/.venv/bin/python evaluation/run_eval.py --base-url https://<vm-host>
    backend/.venv/bin/python evaluation/run_eval.py --limit 5       # quick check

Signs in with EVAL_EMAIL / EVAL_PASSWORD, falling back to AUTH_DEV_EMAIL /
AUTH_DEV_PASSWORD from backend/.env, then a prompt. Each question costs one
Claude call. The backend must have TURNSTILE_SECRET_KEY empty: a script can't
pass the sign-in bot check, so login would fail with 403.

Writes evaluation/results/results-<timestamp>.csv. Map and source checks are
automatic; answer correctness and retrieval relevance are left as empty
columns for a person to grade (fill them in with Y/N).
"""

import argparse
import csv
import getpass
import os
import statistics
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
QUESTIONS = HERE / "questions.csv"
RESULTS_DIR = HERE / "results"
BACKEND_ENV = HERE.parent / "backend" / ".env"


def credentials() -> tuple[str, str]:
    env = dotenv_values(BACKEND_ENV) if BACKEND_ENV.exists() else {}
    email = os.getenv("EVAL_EMAIL") or env.get("AUTH_DEV_EMAIL") or input("Email: ")
    password = (
        os.getenv("EVAL_PASSWORD") or env.get("AUTH_DEV_PASSWORD") or getpass.getpass()
    )
    return email, password


def normalize_url(url: str) -> str:
    url = url.strip().lower().split("#")[0].rstrip("/")
    for prefix in ("https://", "http://", "www."):
        url = url.removeprefix(prefix)
    return url


def check_sources(row: dict, sources: list[dict]) -> str:
    """Y if a cited source matches an expected one; for out-of-scope questions,
    Y if nothing is cited. Blank when there's no expected source to check."""
    returned = {normalize_url(s["url"]) for s in sources}
    if row["category"] == "insufficient_info":
        return "Y" if not returned else "N"
    expected = {
        normalize_url(u)
        for u in row["expected_source_url"].split(";")
        if u.strip().startswith("http")
    }
    if not expected:
        return ""
    return "Y" if returned & expected else "N"


def check_map(row: dict, location: dict | None) -> str:
    expected = row["expected_map_location"].strip().lower()
    got = (location or {}).get("name", "").strip().lower()
    return "Y" if expected == got else "N"


def ask(client: httpx.Client, question: str) -> tuple[int, dict, float]:
    start = time.perf_counter()
    res = client.post(
        "/api/chat", json={"message": question, "timezone": "America/Los_Angeles"}
    )
    elapsed = time.perf_counter() - start
    is_json = res.headers.get("content-type", "").startswith("application/json")
    return res.status_code, res.json() if is_json else {}, elapsed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int, help="only run the first N questions")
    args = parser.parse_args()

    rows = list(csv.DictReader(QUESTIONS.open(newline="")))[: args.limit]
    client = httpx.Client(base_url=args.base_url, timeout=90)
    email, password = credentials()
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    login.raise_for_status()

    results = []
    for row in rows:
        print(f"{row['id']} {row['question']}")
        status, body, elapsed = ask(client, row["question"])
        sources = body.get("sources", [])
        results.append({
            "id": row["id"],
            "category": row["category"],
            "answerable_now": row["answerable_now"],
            "question": row["question"],
            "expected_answer": row["expected_answer"],
            "answer": body.get("answer", body.get("detail", "")),
            "status": status,
            "seconds": f"{elapsed:.2f}",
            "cited_sources": " ; ".join(s["url"] for s in sources),
            "source_ok": check_sources(row, sources) if status == 200 else "N",
            "expected_map_location": row["expected_map_location"],
            "map_location": (body.get("location") or {}).get("name", ""),
            "map_ok": check_map(row, body.get("location")) if status == 200 else "N",
            "answer_correct": "",       # graded by a person
            "retrieval_relevant": "",   # graded by a person
            "grader_notes": "",
        })

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"results-{datetime.now():%Y%m%d-%H%M%S}.csv"
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)

    print_summary(results)
    print(f"\nSaved {out}")


def rate(values: list[str]) -> str:
    graded = [v for v in values if v]
    return f"{sum(v == 'Y' for v in graded)}/{len(graded)}" if graded else "-"


def print_summary(results: list[dict]) -> None:
    times = sorted(float(r["seconds"]) for r in results)
    errors = sum(r["status"] != 200 for r in results)
    print(f"\n{len(results)} questions, {errors} errors")
    print(f"Response time: median {statistics.median(times):.1f}s, "
          f"p90 {times[int(0.9 * (len(times) - 1))]:.1f}s, max {times[-1]:.1f}s")
    by_category = defaultdict(list)
    for r in results:
        by_category[r["category"]].append(r)
    print(f"\n{'category':<18}{'sources ok':>12}{'map ok':>10}")
    for category, rs in by_category.items():
        print(f"{category:<18}{rate([r['source_ok'] for r in rs]):>12}"
              f"{rate([r['map_ok'] for r in rs]):>10}")


if __name__ == "__main__":
    main()
