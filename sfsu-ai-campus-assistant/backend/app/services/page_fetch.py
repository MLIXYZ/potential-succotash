import asyncio
import contextvars
import html
import json
import logging
import os
import re
import time
from datetime import date
from urllib.parse import quote_plus, urljoin, urlsplit

from app.services import page_browser

logger = logging.getLogger(__name__)

OFFICIAL_DOMAINS = ("sfsu.edu", "calstate.edu")
# Approved sites: references the assistant may open directly, any page on them,
# without the link having to come from a document or an earlier lookup. Each
# entry also covers its subdomains, so "edu" is every *.edu site. Pages outside
# sfsu.edu and calstate.edu are not SFSU sources. Add more with
# APPROVED_SITES=host,host in backend/.env.
APPROVED_SITES = (
    "edu",                      # any university site, including SFSU and the Purdue OWL
    "owl.purdue.edu",           # Purdue OWL: citation and writing style
    "arxiv.org",                # preprints
    "pubmed.ncbi.nlm.nih.gov",  # medical and life-science articles
    "pmc.ncbi.nlm.nih.gov",     # PubMed Central full text
    "eric.ed.gov",              # education research
    "doi.org",                  # DOI links; the article must land on an approved site
)
FETCH_TIMEOUT_SECONDS = 8.0
MAX_BYTES = 1_500_000
MAX_TEXT_CHARS = 6000
CACHE_SECONDS = 3600  # only pages that were read are cached; a failed read is retried next time
CACHE_ENTRIES = 200
MAX_URLS = 20
MAX_LINKS = 40
MAX_LABEL_CHARS = 80
MAX_ALLOWED = 200
MAX_QUERY_CHARS = 100
SEARCH_URLS = {
    "www": "https://www.sfsu.edu/search?search={}",
    "bulletin": "https://bulletin.sfsu.edu/search/?search={}",
    "people": "https://www.sfsu.edu/faculty-staff?letter=&search={}",
}
PROFILE_URL = "https://www.sfsu.edu/faculty-staff/{}"
CLASS_SITE = "classes"
CLASS_SEARCH_URL = (
    "https://webapps.sfsu.edu/public/classservices/classsearch/results"
    "?term={}&classCategory=REG"
)
MAX_INSTRUCTOR_CHARS = 40
CLASS_RESULTS_URL = "https://webapps.sfsu.edu/public/classservices/searchresultsjson"
MAX_CLASS_ROWS = 40
TERM_DIGITS = {"winter": 1, "spring": 3, "summer": 5, "fall": 7}
TERM_LAST_MONTH = {"winter": 1, "spring": 5, "summer": 8, "fall": 12}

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
_HIDDEN = re.compile(
    r"<(script|style|noscript|svg|iframe)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL
)
_MAIN = re.compile(r"<main\b.*?</main\s*>", re.IGNORECASE | re.DOTALL)
_BREAK = re.compile(r"<(br|/p|/div|/li|/tr|/h[1-6]|/section|/article)\b[^>]*>", re.IGNORECASE)
_ANCHOR = re.compile(r'<a\b[^>]*?href="([^"#][^"]*)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_COURSE = re.compile(r"([A-Za-z]{1,5}(?: [A-Za-z]{1,4})?)[ \-]*(\d{1,4}[A-Za-z]{0,2})?")
_TERM = re.compile(r"(winter|spring|summer|fall)(?:\D*(\d{4}|\d{2}))?\b")
_TERM_CODE = re.compile(r"2(\d\d)([1357])")
# Bot walls. Purdue's answers 200 OK with "The requested URL was rejected".
_CHALLENGE = (
    "just a moment...",
    "attention required",
    "enable javascript and cookies",
    "the requested url was rejected",
)

_TRAILER = "\\n%{http_code}\\t%{url_effective}\\t%{content_type}"

_cache: dict[str, tuple[float, tuple[str, list] | list | None]] = {}

# How the pages for the current lookup were read: "page" (a plain request),
# "browser" (the headless browser) or "cache". Each lookup runs in its own
# asyncio task, so each sees only its own value. The browser wins over the
# others, since it is what makes a lookup slow.
fetched_via: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "fetched_via", default=None
)


def _note_via(via: str) -> None:
    if fetched_via.get() != "browser":
        fetched_via.set(via)


def enabled() -> bool:
    return os.getenv("PAGE_LOOKUP", "true").lower() == "true"


def _domains_from_env(name: str) -> tuple[str, ...]:
    extra = os.getenv(name, "")
    return tuple(d.strip().lower().lstrip(".") for d in extra.split(",") if "." in d.strip())


def official_domains() -> tuple[str, ...]:
    return OFFICIAL_DOMAINS + _domains_from_env("OFFICIAL_DOMAINS")


def approved_sites() -> tuple[str, ...]:
    return APPROVED_SITES + _domains_from_env("APPROVED_SITES")


def _on(url: str, domains: tuple[str, ...]) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        and not parts.username
        and any(host == domain or host.endswith("." + domain) for domain in domains)
    )


def is_approved_site(url: str) -> bool:
    return _on(url, approved_sites())


def is_official(url: str) -> bool:
    return _on(url, official_domains())


def is_allowed(url: str) -> bool:
    return _on(url, official_domains() + approved_sites())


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


def page_links(markup: str, base_url: str) -> list[tuple[str, str]]:
    main = _MAIN.search(markup)
    body = _HIDDEN.sub(" ", main.group(0)) if main else _DROPPED.sub(" ", markup)
    here = base_url.split("#")[0]
    links: dict[str, str] = {}
    for href, label in _ANCHOR.findall(body):
        url = urljoin(base_url, html.unescape(href)).split("#")[0]
        label = re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", label))).strip()
        if label and url != here and url not in links and is_allowed(url):
            links[url] = label[:MAX_LABEL_CHARS]
        if len(links) >= MAX_LINKS:
            break
    return [(label, url) for url, label in links.items()]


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


def _usable(fetched: tuple[int, str, str, str] | None) -> tuple[str, list] | None:
    if fetched is None:
        return None
    status, final_url, content_type, markup = fetched
    if status != 200 or not is_allowed(final_url) or "html" not in content_type:
        return None
    if _challenged(markup):
        return None
    text = page_text(markup)
    return (text, page_links(markup, final_url)) if text else None


async def _download(url: str, rendered: bool = False) -> tuple[str, list] | None:
    # Every page is read in headless Chrome (Playwright), as a student's browser
    # would. curl is only the fallback for a server where the browser can't
    # start (it then switches itself off and logs a warning).
    if page_browser.enabled():
        _note_via("browser")
        fetched = await page_browser.fetch(url, wait_idle=rendered)
        if fetched is not None or page_browser.enabled():
            return _usable(fetched)
    _note_via("page")
    return _usable(await _fetch(url))


async def _open(url: str, allowed: list[str], rendered: bool = False) -> str | None:
    cached = _cache.get(url)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        page = cached[1]
        if fetched_via.get() is None:
            fetched_via.set("cache")
    else:
        try:
            page = await _download(url, rendered)
        except (OSError, ValueError):
            logger.info("Page lookup failed for %s", url)
            page = None
        if page is not None:
            if len(_cache) >= CACHE_ENTRIES:
                _cache.pop(next(iter(_cache)))
            _cache[url] = (time.monotonic(), page)
    if page is None:
        return None
    text, links = page
    for _, link in links:
        if link not in allowed and len(allowed) < MAX_ALLOWED:
            allowed.append(link)
    if not links:
        return text
    listed = "\n".join(f"- {label}: {link}" for label, link in links)
    return f"{text}\n\nLinks on this page:\n{listed}"


async def read_page(url: str, allowed: list[str]) -> str | None:
    # Official pages must have been linked to; approved sites can be opened directly.
    if not is_allowed(url) or (url not in allowed and not is_approved_site(url)):
        return None
    return await _open(url, allowed)


def class_term(term: str | None, today: date | None = None) -> tuple[str, str]:
    today = today or date.today()
    text = (term or "").strip().lower()
    coded = _TERM_CODE.fullmatch(text)
    if coded:
        season = next(name for name, digit in TERM_DIGITS.items() if str(digit) == coded[2])
        return text, f"{season.title()} 20{coded[1]}"
    named = _TERM.search(text)
    if named:
        season = named[1]
        if named[2]:
            year = 2000 + int(named[2]) % 100
        else:
            year = today.year + (today.month > TERM_LAST_MONTH[season])
    elif today.month <= 4:
        season, year = "spring", today.year
    elif today.month <= 10:
        season, year = "fall", today.year
    else:
        season, year = "spring", today.year + 1
    return f"2{year % 100:02d}{TERM_DIGITS[season]}", f"{season.title()} {year}"


def class_course(query: str) -> tuple[str, str] | None:
    found = _COURSE.fullmatch(" ".join(query.split()))
    if not found:
        return None
    return found[1].upper(), (found[2] or "").upper()


def class_instructor(instructor: str | None) -> str:
    return " ".join((instructor or "").split())[:MAX_INSTRUCTOR_CHARS]


def class_search_url(
    query: str, term: str | None = None, instructor: str | None = None
) -> str | None:
    course = class_course(query)
    name = class_instructor(instructor)
    if course is None and not name:
        return None
    url = CLASS_SEARCH_URL.format(class_term(term)[0])
    if course:
        subject, number = course
        url += f"&subject={quote_plus(subject)}"
        if number:
            url += f"&categoryNumber={quote_plus(number)}"
    if name:
        url += f"&instructorLastName={quote_plus(name)}"
    return url


def _cell(value) -> str:
    text = _TAG.sub(" ", re.sub(r"<hr\s*/?>", "; ", str(value), flags=re.IGNORECASE))
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _class_row(row: list, allowed: list[str]) -> str | None:
    if len(row) < 11:
        return None
    link = _ANCHOR.search(str(row[0]))
    mode = re.split(r"<div", str(row[7]), maxsplit=1)[0]
    line = (
        f"- {_cell(row[0])} {_cell(row[2])} | {_cell(row[1])} | {_cell(row[3])} units"
        f" | class number {_cell(row[4])} | {_cell(row[6]) or 'meeting time not listed'}"
        f" | {_cell(mode)} | instructor: {_cell(row[8]) or 'not listed'}"
        f" | seats remaining: {_cell(row[9])} | waitlist spots remaining: {_cell(row[10])}"
    )
    notes = _cell(row[5])
    if notes:
        line += f" | {notes}"
    if link:
        details = urljoin(CLASS_RESULTS_URL, html.unescape(link[1]))
        if is_allowed(details):
            if details not in allowed and len(allowed) < MAX_ALLOWED:
                allowed.append(details)
            line += f" | details: {details}"
    return line


async def _fetch_classes(url: str) -> list | None:
    command = [
        "curl", "--silent", "--fail", "--compressed", "--location", "--max-redirs", "3",
        "--proto", "=https", "--proto-redir", "=https", "--cookie", "",
        "--max-time", str(int(FETCH_TIMEOUT_SECONDS)), "--max-filesize", str(MAX_BYTES),
    ]
    for name, value in BROWSER_HEADERS.items():
        command += ["--header", f"{name}: {value}"]
    command += ["--output", os.devnull, url, "--output", "-", CLASS_RESULTS_URL]
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 2 * FETCH_TIMEOUT_SECONDS + 2)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return None
    if process.returncode != 0:
        return None
    try:
        rows = json.loads(output.decode("utf-8", "replace")).get("aaData")
    except (ValueError, AttributeError):
        return None
    return rows if isinstance(rows, list) else None


async def class_search(
    query: str, term: str | None, allowed: list[str], instructor: str | None = None
) -> str | None:
    url = class_search_url(query, term, instructor)
    if url is None:
        return None
    cached = _cache.get(url)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        rows = cached[1]
        if fetched_via.get() is None:
            fetched_via.set("cache")
    else:
        _note_via("page")
        try:
            rows = await _fetch_classes(url)
        except OSError:
            logger.info("Class search failed for %s", url)
            rows = None
        if rows is None:
            return None
        if len(_cache) >= CACHE_ENTRIES:
            _cache.pop(next(iter(_cache)))
        _cache[url] = (time.monotonic(), rows)
    if url not in allowed:
        allowed.append(url)
    course = " ".join(class_course(query) or ()).strip()
    name = class_instructor(instructor)
    taught = f"instructor {name}" if name else ""
    subject = ", ".join(part for part in (course, taught) if part)
    heading = f"Class schedule for {subject}, {class_term(term)[1]}:\nPage: {url}"
    lines = [line for line in (_class_row(row, allowed) for row in rows[:MAX_CLASS_ROWS]) if line]
    if not lines:
        if name:
            wanted = f"{course} sections" if course else "sections"
            return f"{heading}\nNo {wanted} with instructor {name} are listed for this term."
        return f"{heading}\nNo sections of {course} are listed for this term."
    if len(rows) > MAX_CLASS_ROWS:
        lines.append(f"({len(rows) - MAX_CLASS_ROWS} more sections are on the page.)")
    return "\n".join([heading, f"{len(rows)} sections listed:", *lines])


def search_url(
    query: str, site: str, term: str | None = None, instructor: str | None = None
) -> str | None:
    if site == CLASS_SITE:
        return class_search_url(query, term, instructor)
    query = " ".join(query.split())[:MAX_QUERY_CHARS]
    if not query or site not in SEARCH_URLS:
        return None
    return SEARCH_URLS[site].format(quote_plus(query))


async def search(
    query: str,
    site: str,
    allowed: list[str],
    term: str | None = None,
    instructor: str | None = None,
) -> str | None:
    if site == CLASS_SITE:
        return await class_search(query, term, allowed, instructor)
    query = " ".join(query.split())[:MAX_QUERY_CHARS]
    if not query or site not in SEARCH_URLS:
        return None
    if site == "people":
        slug = "-".join(re.findall(r"[a-z]+", query.lower()))
        profile = PROFILE_URL.format(slug)
        if "-" in slug:
            found = await _open(profile, allowed)
            if found:
                if profile not in allowed:
                    allowed.append(profile)
                return f"Directory profile at {profile}:\n{found}"
        query = query.split()[-1]
    return await _open(SEARCH_URLS[site].format(quote_plus(query)), allowed, site == "www")


async def _check(urls: list[str]) -> None:
    for url in urls:
        site, _, query = url.partition(":")
        if site in SEARCH_URLS or site == CLASS_SITE:
            started = time.monotonic()
            found = await search(query, site, [])
            seconds = time.monotonic() - started
            if found is None:
                print(f"FAILED   search {site}: {query}  {seconds:.1f}s")
            else:
                links = found.partition("Links on this page:\n")[2].splitlines()
                print(f"OK       search {site}: {query}  {len(links)} links, {seconds:.1f}s")
                for line in links[:5]:
                    print(f"         {line}")
            continue
        if not is_allowed(url):
            domains = ", ".join(official_domains())
            print(f"REFUSED  {url}  (only https pages on {domains} are read)")
            continue
        started = time.monotonic()
        fetched = await _fetch(url)
        via = "curl"
        if _blocked(fetched) and page_browser.enabled():
            fetched = await page_browser.fetch(url)
            via = "browser"
        page = _usable(fetched)
        text = page[0] if page else None
        seconds = time.monotonic() - started
        if text is None:
            status = fetched[0] if fetched else "no response"
            print(f"FAILED   {url}  via {via}, {status}, {seconds:.1f}s")
        else:
            preview = " | ".join(text.splitlines()[:4])[:200]
            print(f"OK       {url}  via {via}, {len(text)} chars, "
                  f"{len(page[1])} links, {seconds:.1f}s")
            print(f"         {preview}")
    await page_browser.close()


if __name__ == "__main__":
    import sys

    asyncio.run(_check(sys.argv[1:] or [
        "https://bulletin.sfsu.edu/programs/",
        "https://www.sfsu.edu/departments/registrar",
    ]))
