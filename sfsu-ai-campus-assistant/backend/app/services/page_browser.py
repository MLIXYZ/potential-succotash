import asyncio
import logging
import os

logger = logging.getLogger(__name__)

NAVIGATION_TIMEOUT_MS = 15000
IDLE_TIMEOUT_MS = 8000
CHALLENGE_WAIT_SECONDS = 12.0
POLL_SECONDS = 0.5
MAX_CONCURRENT_PAGES = 4
CHALLENGE_TITLES = ("just a moment", "attention required")

_start_lock = asyncio.Lock()
_pages = asyncio.Semaphore(MAX_CONCURRENT_PAGES)
_playwright = None
_browser = None
_context = None
_unavailable = False


def enabled() -> bool:
    return not _unavailable and os.getenv("PAGE_BROWSER", "true").lower() == "true"


async def _ready():
    global _playwright, _browser, _context, _unavailable
    async with _start_lock:
        if _context is not None and _browser is not None and _browser.is_connected():
            return _context
        await _shutdown()
        try:
            from playwright.async_api import async_playwright

            _playwright = await async_playwright().start()
            # "chromium" is Playwright's own build of Chrome (`playwright install
            # chromium`); "chrome" is Google Chrome itself (`playwright install chrome`).
            channel = os.getenv("PAGE_BROWSER_CHANNEL", "chromium")
            _browser = await _playwright.chromium.launch(channel=channel, headless=True)
            probe = await _browser.new_page()
            agent = await probe.evaluate("navigator.userAgent")
            agent = agent.replace("HeadlessChrome", "Chrome")
            await probe.close()
            _context = await _browser.new_context(user_agent=agent)
        except Exception:
            logger.warning("Headless browser unavailable; page lookups fall back to curl",
                           exc_info=True)
            await _shutdown()
            _unavailable = True
            return None
        return _context


async def _shutdown() -> None:
    global _playwright, _browser, _context
    for closing in (_context, _browser):
        if closing is not None:
            try:
                await closing.close()
            except Exception:
                pass
    if _playwright is not None:
        try:
            await _playwright.stop()
        except Exception:
            pass
    _playwright = _browser = _context = None


async def close() -> None:
    async with _start_lock:
        await _shutdown()


async def _settled_markup(page) -> str | None:
    from playwright.async_api import Error

    waited = 0.0
    while waited <= CHALLENGE_WAIT_SECONDS:
        try:
            title = (await page.title()).lower()
            if not any(marker in title for marker in CHALLENGE_TITLES):
                return await page.content()
        except Error:
            pass
        await asyncio.sleep(POLL_SECONDS)
        waited += POLL_SECONDS
    return None


async def fetch(url: str, wait_idle: bool = False) -> tuple[int, str, str, str] | None:
    if not enabled():
        return None
    context = await _ready()
    if context is None:
        return None
    from playwright.async_api import Error

    async with _pages:
        page = None
        try:
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
            if wait_idle:
                try:
                    await page.wait_for_load_state("networkidle", timeout=IDLE_TIMEOUT_MS)
                except Error:
                    pass
            markup = await _settled_markup(page)
            if markup is None:
                return None
            return 200, page.url, "text/html", markup
        except Error:
            logger.info("Headless browser could not load %s", url)
            return None
        finally:
            if page is not None:
                try:
                    await page.close()
                except Error:
                    pass
