import asyncio
import html
import logging
import os
import re
import time
from urllib.parse import urlsplit

from app.services import page_browser

logger = logging.getLogger(__name__)

ALLOWED_DOMAIN = "sfsu.edu"
FETCH_TIMEOUT_SECONDS = 8.0
MAX_BYTES = 1_500_000
MAX_TEXT_CHARS = 6000
CACHE_SECONDS = 3600
CACHE_ENTRIES = 200
MAX_URLS = 20

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_DROPPED = re.compile(
    r"<(script|style|noscript|svg|nav|header|footer|form|iframe)\b.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_MAIN = re.compile(r"<main\b.*?</main\s*>", re.IGNORECASE | re.DOTALL)
_BREAK = re.compile(r"<(br|/p|/div|/li|/tr|/h[1-6]|/section|/article)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_CHALLENGE = ("just a moment...", "attention required", "enable javascript and cookies")

_TRAILER = "\\n%{http_code}\\t%{url_effective}\\t%{content_type}"

_cache: dict[str, tuple[float, str | None]] = {}


def enabled() -> bool:
    return os.getenv("PAGE_LOOKUP", "true").lower() == "true"


def is_allowed(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        and not parts.username
        and (host == ALLOWED_DOMAIN or host.endswith("." + ALLOWED_DOMAIN))
    )


def allowed_urls(documents: list[dict]) -> list[str]:
    urls: list[str] = []
    for doc in documents:
        candidates = [doc.get("source") or "", *_URL.findall(doc.get("content") or "")]
        for url in candidates:
            url = url.rstrip(".,;:")
            if is_allowed(url) and url not in urls:
                urls.append(url)
    return urls[:MAX_URLS]


def page_text(markup: str) -> str:
    main = _MAIN.search(markup)
    body = _DROPPED.sub(" ", main.group(0) if main else markup)
    body = _TAG.sub(" ", _BREAK.sub("\n", body))
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in html.unescape(body).splitlines())
    return "\n".join(line for line in lines if line)[:MAX_TEXT_CHARS]


def _curl_command(url: str) -> list[str]:
    command = [
        "curl", "--silent", "--show-error", "--compressed", "--location",
        "--max-redirs", "3", "--proto", "=https", "--proto-redir", "=https",
        "--max-time", str(int(FETCH_TIMEOUT_SECONDS)), "--max-filesize", str(MAX_BYTES),
        "--write-out", _TRAILER,
    ]
    for name, value in BROWSER_HEADERS.items():
        command += ["--header", f"{name}: {value}"]
    return [*command, "--", url]


async def _fetch(url: str) -> tuple[int, str, str, str] | None:
    process = await asyncio.create_subprocess_exec(
        *_curl_command(url),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), FETCH_TIMEOUT_SECONDS + 2)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return None
    body, _, trailer = output.decode("utf-8", "replace").rpartition("\n")
    fields = trailer.split("\t")
    if process.returncode != 0 or len(fields) != 3 or not fields[0].isdigit():
        return None
    return int(fields[0]), fields[1], fields[2], body


def _challenged(markup: str) -> bool:
    return any(marker in markup[:3000].lower() for marker in _CHALLENGE)


def _blocked(fetched: tuple[int, str, str, str] | None) -> bool:
    return fetched is not None and (fetched[0] in (403, 503) or _challenged(fetched[3]))


def _usable(fetched: tuple[int, str, str, str] | None) -> str | None:
    if fetched is None:
        return None
    status, final_url, content_type, markup = fetched
    if status != 200 or not is_allowed(final_url) or "html" not in content_type:
        return None
    if _challenged(markup):
        return None
    return page_text(markup) or None


async def _download(url: str) -> str | None:
    fetched = await _fetch(url)
    if _blocked(fetched) and page_browser.enabled():
        fetched = await page_browser.fetch(url)
    return _usable(fetched)


async def read_page(url: str, allowed: list[str]) -> str | None:
    if url not in allowed or not is_allowed(url):
        return None
    cached = _cache.get(url)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    try:
        text = await _download(url)
    except (OSError, ValueError):
        logger.info("Page lookup failed for %s", url)
        text = None
    if len(_cache) >= CACHE_ENTRIES:
        _cache.pop(next(iter(_cache)))
    _cache[url] = (time.monotonic(), text)
    return text


async def _check(urls: list[str]) -> None:
    for url in urls:
        if not is_allowed(url):
            print(f"REFUSED  {url}  (only https pages on {ALLOWED_DOMAIN} are read)")
            continue
        started = time.monotonic()
        fetched = await _fetch(url)
        via = "curl"
        if _blocked(fetched) and page_browser.enabled():
            fetched = await page_browser.fetch(url)
            via = "browser"
        text = _usable(fetched)
        seconds = time.monotonic() - started
        if text is None:
            status = fetched[0] if fetched else "no response"
            print(f"FAILED   {url}  via {via}, {status}, {seconds:.1f}s")
        else:
            preview = " | ".join(text.splitlines()[:4])[:200]
            print(f"OK       {url}  via {via}, {len(text)} chars, {seconds:.1f}s")
            print(f"         {preview}")
    await page_browser.close()


if __name__ == "__main__":
    import sys

    asyncio.run(_check(sys.argv[1:] or [
        "https://bulletin.sfsu.edu/programs/",
        "https://www.sfsu.edu/departments/registrar",
    ]))
