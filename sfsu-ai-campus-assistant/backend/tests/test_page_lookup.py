import asyncio
from types import SimpleNamespace

import pytest

from app.services import claude_service, page_fetch
from app.services.timing import Timings

PAGE = "https://www.sfsu.edu/departments/registrar"
DOCS = [{
    "title": "Registrar's Office",
    "source": PAGE,
    "content": "website url: https://registrar.sfsu.edu/forms. See http://evil.example/x",
    "buildings": [],
}]


def test_only_https_sfsu_links_from_the_documents_are_allowed():
    assert page_fetch.allowed_urls(DOCS) == [PAGE, "https://registrar.sfsu.edu/forms"]
    assert not page_fetch.is_allowed("http://www.sfsu.edu/")
    assert not page_fetch.is_allowed("https://sfsu.edu.evil.example/")
    assert not page_fetch.is_allowed("https://user@www.sfsu.edu/")
    assert not page_fetch.is_allowed("https://www.sfsu.edu:8443/")
    assert not page_fetch.is_allowed("https://127.0.0.1/")


def test_page_text_keeps_the_main_content_only():
    markup = (
        "<html><head><script>x()</script></head><body><nav>Menu</nav>"
        "<main><h1>Hours</h1><p>Open 9&nbsp;a.m. &amp; later</p><style>p{}</style></main>"
        "<footer>Footer</footer></body></html>"
    )
    assert page_fetch.page_text(markup) == "Hours\nOpen 9 a.m. & later"


async def test_read_page_refuses_urls_that_are_not_on_file(monkeypatch):
    # An official domain that isn't an approved site still needs the link on file.
    monkeypatch.setenv("OFFICIAL_DOMAINS", "partner.example.org")
    assert await page_fetch.read_page("https://www.partner.example.org/other", [PAGE]) is None
    assert await page_fetch.read_page("https://news.example.com/", [PAGE]) is None


@pytest.fixture
def served(monkeypatch):
    calls = []
    state = {
        "status": 200,
        "url": PAGE,
        "type": "text/html; charset=UTF-8",
        "body": "<main><p>Transcripts cost $10.</p></main>",
    }

    async def fake_fetch(url):
        calls.append(url)
        return state["status"], state["url"], state["type"], state["body"]

    monkeypatch.setattr(page_fetch, "_fetch", fake_fetch)
    monkeypatch.setattr(page_fetch.page_browser, "enabled", lambda: False)
    page_fetch._cache.clear()
    return calls, state


async def test_read_page_caches_what_it_read(served):
    calls, _ = served
    assert await page_fetch.read_page(PAGE, [PAGE]) == "Transcripts cost $10."
    assert await page_fetch.read_page(PAGE, [PAGE]) == "Transcripts cost $10."
    assert calls == [PAGE]


async def test_a_failed_read_is_not_cached(served):
    calls, state = served
    state.update(status=403, body="<title>Just a moment...</title>")
    assert await page_fetch.read_page(PAGE, [PAGE]) is None
    state.update(status=200, body="<main><p>Transcripts cost $10.</p></main>")
    assert await page_fetch.read_page(PAGE, [PAGE]) == "Transcripts cost $10."
    assert calls == [PAGE, PAGE]


OWL = "https://owl.purdue.edu/owl/research_and_citation/apa_style/apa_formatting_and_style_guide/general_format.html"


async def test_an_approved_site_can_be_opened_without_being_linked(served):
    _, state = served
    state.update(url=OWL, body="<main><p>Use 12-pt Times New Roman.</p></main>")

    assert await page_fetch.read_page(OWL, []) == "Use 12-pt Times New Roman."
    # Any .edu page, SFSU's included, opens without a link on file; https only.
    state.update(url=PAGE, body="<main><p>Transcripts cost $10.</p></main>")
    assert await page_fetch.read_page(PAGE, []) == "Transcripts cost $10."
    assert await page_fetch.read_page("http://owl.purdue.edu/owl/", []) is None
    assert await page_fetch.read_page("https://edu.example.com/", []) is None


@pytest.mark.parametrize("url", [
    "https://www.berkeley.edu/",
    "https://arxiv.org/abs/1706.03762",
    "https://pubmed.ncbi.nlm.nih.gov/31978945/",
    "https://pmc.ncbi.nlm.nih.gov/articles/PMC7092803/",
    "https://eric.ed.gov/?id=EJ1172284",
    "https://doi.org/10.48550/arXiv.1706.03762",
])
def test_article_and_university_sites_are_approved(url):
    assert page_fetch.is_approved_site(url)


@pytest.mark.parametrize("url", [
    "https://www.ncbi.nlm.nih.gov/",   # only PubMed and PMC, not all of NCBI
    "https://notarxiv.org/",
    "https://example.com/arxiv.org",
    "https://scholar.google.com/",
])
def test_other_sites_are_not_approved(url):
    assert not page_fetch.is_approved_site(url)


def test_more_approved_sites_can_be_added(monkeypatch):
    assert not page_fetch.is_approved_site("https://guides.example.org/apa")
    monkeypatch.setenv("APPROVED_SITES", "guides.example.org")
    assert page_fetch.is_approved_site("https://guides.example.org/apa")
    assert page_fetch.is_allowed("https://guides.example.org/apa")


def test_approved_pages_get_a_readable_source_title():
    assert claude_service._approved_page_title(OWL) == "Purdue OWL: General format"
    assert claude_service._approved_page_title("https://owl.purdue.edu/owl/index.html") == "Purdue OWL"
    assert claude_service._approved_page_title("https://arxiv.org/abs/1706.03762") == "arxiv.org: 1706.03762"


def test_sfsu_pages_keep_their_usual_source_title():
    documents = []
    claude_service._page_document(documents, PAGE)
    assert documents[0]["title"] == PAGE


def test_curl_is_called_with_browser_headers_and_https_only():
    command = page_fetch._curl_command(PAGE)
    assert command[0] == "curl"
    assert command[-2:] == ["--", PAGE]
    assert any("Chrome" in part for part in command)
    assert command[command.index("--proto-redir") + 1] == "=https"


@pytest.mark.parametrize("change", [
    {"status": 403, "body": "<title>Just a moment...</title>"},
    {"body": "<html><title>Just a moment...</title></html>"},
    {"status": 404},
    {"url": "https://evil.example/landing"},
    {"type": "application/pdf"},
    # Purdue's firewall answers 200 OK with this page.
    {"body": "<p>The requested URL was rejected. Please consult with your administrator.</p>"},
])
async def test_read_page_gives_nothing_for_blocked_or_unusable_pages(served, change):
    _, state = served
    state.update(change)
    assert await page_fetch.read_page(PAGE, [PAGE]) is None


async def test_a_blocked_page_is_retried_in_the_headless_browser(served, monkeypatch):
    calls, state = served
    state.update(status=403, body="<title>Just a moment...</title>")
    opened = []

    async def fake_browser(url, wait_idle=False):
        opened.append(url)
        return 200, url, "text/html", "<main><p>Read in the browser.</p></main>"

    monkeypatch.setattr(page_fetch.page_browser, "enabled", lambda: True)
    monkeypatch.setattr(page_fetch.page_browser, "fetch", fake_browser)

    async def read():
        # Its own task, like each lookup, so fetched_via starts empty.
        text = await page_fetch.read_page(PAGE, [PAGE])
        return text, page_fetch.fetched_via.get()

    assert await asyncio.create_task(read()) == ("Read in the browser.", "browser")
    assert opened == [PAGE]
    # Read again: served from the cache, without the browser.
    assert await asyncio.create_task(read()) == ("Read in the browser.", "cache")
    assert opened == [PAGE]


async def test_pages_are_read_in_chrome_and_curl_only_if_it_cannot_start(served, monkeypatch):
    calls, _ = served
    available = {"browser": True}

    async def chrome(url, wait_idle=False):
        return 200, url, "text/html", "<main><p>From Chrome.</p></main>"

    monkeypatch.setattr(page_fetch.page_browser, "enabled", lambda: available["browser"])
    monkeypatch.setattr(page_fetch.page_browser, "fetch", chrome)
    assert await page_fetch.read_page(PAGE, [PAGE]) == "From Chrome."
    assert calls == []

    # A page Chrome can't load is simply unavailable: no curl retry.
    async def failed(url, wait_idle=False):
        return None

    page_fetch._cache.clear()
    monkeypatch.setattr(page_fetch.page_browser, "fetch", failed)
    assert await page_fetch.read_page(PAGE, [PAGE]) is None
    assert calls == []

    # Chrome won't start on this server: it switches itself off, and curl reads.
    async def cannot_start(url, wait_idle=False):
        available["browser"] = False
        return None

    monkeypatch.setattr(page_fetch.page_browser, "fetch", cannot_start)
    assert await page_fetch.read_page(PAGE, [PAGE]) == "Transcripts cost $10."
    assert calls == [PAGE]


def tool_call(url, call_id="toolu_1"):
    return SimpleNamespace(type="tool_use", id=call_id, name="read_page", input={"url": url})


def text(value):
    return SimpleNamespace(type="text", text=value)


@pytest.fixture
def live(monkeypatch):
    sent = []
    replies = []

    class FakeClient:
        def __init__(self, **kwargs):
            self.messages = SimpleNamespace(create=self.create)

        async def create(self, **kwargs):
            sent.append(kwargs)
            return replies.pop(0)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    read = []

    async def fake_read(url, allowed):
        read.append(url)
        return "Transcripts cost $10." if url == PAGE else None

    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(claude_service, "AsyncAnthropic", FakeClient)
    monkeypatch.setattr(page_fetch, "read_page", fake_read)
    return sent, replies, read


def reply(stop_reason, *content):
    return SimpleNamespace(stop_reason=stop_reason, content=list(content))


async def test_claude_can_read_a_page_then_answer(live):
    sent, replies, read = live
    replies += [
        reply("tool_use", tool_call(PAGE)),
        reply("end_turn", text("Transcripts cost $10 [1].")),
    ]

    answer = await claude_service.generate_answer("How much is a transcript?", DOCS)

    assert answer == "Transcripts cost $10 [1]."
    assert read == [PAGE]
    assert sent[0]["tools"] == [claude_service.READ_PAGE_TOOL, claude_service.SEARCH_TOOL]
    result = sent[1]["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "toolu_1"
    assert result["is_error"] is False
    assert "Transcripts cost $10." in result["content"]
    assert "document [1]" in result["content"]


async def test_a_page_linked_inside_a_document_becomes_its_own_citable_source(live, monkeypatch):
    from app.services.citations import cited_sources

    sent, replies, read = live
    forms = "https://registrar.sfsu.edu/forms"

    async def fake_read(url, allowed):
        return "Form A is due May 1."

    monkeypatch.setattr(page_fetch, "read_page", fake_read)
    replies += [
        reply("tool_use", tool_call(forms)),
        reply("end_turn", text("Form A is due May 1 [2].")),
    ]
    documents = [dict(DOCS[0])]

    answer = await claude_service.generate_answer("When is form A due?", documents)

    assert "document [2]" in sent[1]["messages"][-1]["content"][0]["content"]
    assert cited_sources(answer, documents) == [
        {"title": "Registrar's Office (linked page)", "url": forms}
    ]


async def test_a_failed_lookup_is_reported_quietly_and_the_answer_still_comes(live):
    sent, replies, read = live
    replies += [
        reply("tool_use", tool_call("https://www.sfsu.edu/blocked")),
        reply("end_turn", text("Check with the Registrar.")),
    ]

    assert await claude_service.generate_answer("q", DOCS) == "Check with the Registrar."
    result = sent[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True
    assert result["content"] == claude_service.PAGE_UNAVAILABLE


async def test_page_lookups_stop_after_four_rounds(live):
    sent, replies, read = live
    replies += [reply("tool_use", tool_call(PAGE, f"call{i}")) for i in range(5)]
    replies.append(reply("end_turn", text("Final answer.")))

    assert await claude_service.generate_answer("q", DOCS) == "Final answer."
    assert read == [PAGE] * 4
    assert sent[5]["messages"][-1]["content"][0]["is_error"] is True
    assert len(sent) == 6


async def test_lookup_rounds_are_cached_within_the_four_cache_point_limit(live):
    sent, replies, read = live
    replies += [reply("tool_use", tool_call(PAGE, f"call{i}")) for i in range(5)]
    replies.append(reply("end_turn", text("Final answer.")))

    await claude_service.generate_answer("q", DOCS)

    def cache_points(request):
        blocks = list(request["system"])
        for message in request["messages"]:
            if isinstance(message["content"], list):
                blocks += [b for b in message["content"] if isinstance(b, dict)]
        return sum("cache_control" in b for b in blocks)

    assert [cache_points(r) for r in sent] == [1, 2, 3, 4, 4, 4]
    # The newest round's results carry the cache point the next round reads.
    assert "cache_control" in sent[1]["messages"][-1]["content"][-1]


async def test_tools_are_offered_even_without_documents_unless_switched_off(live, monkeypatch):
    sent, replies, _ = live
    replies += [reply("end_turn", text("A")), reply("end_turn", text("B"))]

    await claude_service.generate_answer("q", [])
    monkeypatch.setenv("PAGE_LOOKUP", "false")
    await claude_service.generate_answer("q", DOCS)

    assert len(sent[0]["tools"]) == 2
    assert "tools" not in sent[1]


async def test_claude_can_search_then_open_a_result(live, monkeypatch):
    sent, replies, read = live
    result_page = "https://www.sfsu.edu/departments/registrar/transcripts"
    searched = []

    async def fake_search(query, site, allowed):
        searched.append((query, site))
        allowed.append(result_page)
        return f"Transcripts\n\nLinks on this page:\n- Transcripts: {result_page}"

    async def fake_read(url, allowed):
        read.append(url)
        return "Order transcripts online." if url in allowed else None

    monkeypatch.setattr(page_fetch, "search", fake_search)
    monkeypatch.setattr(page_fetch, "read_page", fake_read)
    search_call = SimpleNamespace(
        type="tool_use", id="s1", name="search_sfsu",
        input={"query": "order transcript", "site": "www"},
    )
    replies += [
        reply("tool_use", search_call),
        reply("tool_use", tool_call(result_page, "r1")),
        reply("end_turn", text("Order transcripts online [1].")),
    ]

    answer = await claude_service.generate_answer("How do I order a transcript?", [])

    assert answer == "Order transcripts online [1]."
    assert searched == [("order transcript", "www")]
    assert read == [result_page]
    first = sent[1]["messages"][-1]["content"][0]
    assert first["is_error"] is False and "not a source" in first["content"]
    assert "document [1]" in sent[2]["messages"][-1]["content"][0]["content"]


def test_page_links_keeps_sfsu_links_from_the_main_content():
    markup = (
        '<nav><a href="/menu">Menu</a></nav><main>'
        '<a href="/departments/registrar/transcripts">Order  <b>transcripts</b></a>'
        '<a href="https://evil.example/x">Elsewhere</a>'
        '<a href="#top">Top</a>'
        '<a href="https://bulletin.sfsu.edu/programs/#C">Programs</a>'
        '<a href="/departments/registrar/transcripts">Again</a></main>'
    )
    assert page_fetch.page_links(markup, PAGE) == [
        ("Order transcripts", "https://www.sfsu.edu/departments/registrar/transcripts"),
        ("Programs", "https://bulletin.sfsu.edu/programs/"),
    ]


async def test_links_on_a_page_can_be_followed_next(served):
    calls, state = served
    transcripts = "https://www.sfsu.edu/departments/registrar/transcripts"
    state.update(body=f'<main><p>Registrar.</p><a href="{transcripts}">Transcripts</a></main>')
    allowed = [PAGE]

    text_read = await page_fetch.read_page(PAGE, allowed)

    assert text_read == (
        f"Registrar.\nTranscripts\n\nLinks on this page:\n- Transcripts: {transcripts}"
    )
    assert allowed == [PAGE, transcripts]
    state.update(url=transcripts, body="<main><p>Order online.</p></main>")
    assert await page_fetch.read_page(transcripts, allowed) == "Order online."


async def test_search_builds_the_site_search_url(served, monkeypatch):
    calls, state = served
    state.update(url="https://bulletin.sfsu.edu/search/?search=cs+minor")
    assert await page_fetch.search("  cs   minor ", "bulletin", []) == "Transcripts cost $10."
    assert calls == ["https://bulletin.sfsu.edu/search/?search=cs+minor"]
    assert await page_fetch.search("cs minor", "elsewhere", []) is None
    assert await page_fetch.search("   ", "bulletin", []) is None

    opened = []

    async def fake_browser(url, wait_idle=False):
        opened.append((url, wait_idle))
        return 200, url, "text/html", "<main><p>Results.</p></main>"

    monkeypatch.setattr(page_fetch.page_browser, "enabled", lambda: True)
    monkeypatch.setattr(page_fetch.page_browser, "fetch", fake_browser)
    assert await page_fetch.search("transcript", "www", []) == "Results."
    assert opened == [("https://www.sfsu.edu/search?search=transcript", True)]


async def test_people_search_opens_the_profile_or_falls_back_to_the_surname(served):
    calls, state = served
    profile = "https://www.sfsu.edu/faculty-staff/jeff-wilson"
    state.update(url=profile, body="<main><p>Jeff Wilson, Vice President.</p></main>")
    allowed = []

    found = await page_fetch.search("Jeff Wilson", "people", allowed)

    assert found == f"Directory profile at {profile}:\nJeff Wilson, Vice President."
    assert calls == [profile]
    assert allowed == [profile]

    calls.clear()
    page_fetch._cache.clear()
    state.update(status=404)
    assert await page_fetch.search("Jane Q. Doe", "people", []) is None
    assert calls == [
        "https://www.sfsu.edu/faculty-staff/jane-q-doe",
        "https://www.sfsu.edu/faculty-staff?letter=&search=Doe",
    ]


def test_page_links_include_the_section_menu_inside_the_main_content():
    people = "https://www.sfsu.edu/departments/computer-science/people-computer-science"
    markup = (
        '<header><nav><a href="/apply">Apply</a></nav></header><main>'
        f'<nav aria-label="More In This Section"><a href="{people}">People</a></nav>'
        "<p>Welcome.</p></main>"
    )
    base = "https://www.sfsu.edu/departments/computer-science"
    assert page_fetch.page_links(markup, base) == [("People", people)]


def test_activities_describe_each_lookup_for_the_student():
    response = reply(
        "tool_use",
        tool_call("https://www.sfsu.edu/departments/computer-science/people-computer-science/"),
        SimpleNamespace(type="tool_use", id="s", name="search_sfsu",
                        input={"query": "Jeff Wilson", "site": "people"}),
        text("ignored"),
    )
    assert claude_service._activities(response) == [
        "Reading www.sfsu.edu/departments/computer-science/people-computer-science",
        "Searching the staff directory for “Jeff Wilson”",
    ]


def test_official_domains_cover_sfsu_and_calstate_and_can_be_extended(monkeypatch):
    assert page_fetch.is_allowed("https://www.calstate.edu/apply")
    assert page_fetch.is_allowed("https://bulletin.sfsu.edu/programs/")
    assert not page_fetch.is_allowed("https://notcalstate.edu/")
    assert not page_fetch.is_allowed("https://partner.example.org/")
    monkeypatch.setenv("OFFICIAL_DOMAINS", "Partner.Example.org, nodots")
    assert page_fetch.is_allowed("https://www.partner.example.org/page")
    assert not page_fetch.is_allowed("https://nodots/")


async def test_lookup_steps_are_recorded_with_their_outcome(live, monkeypatch):
    sent, replies, read = live

    async def no_results(query, site, allowed):
        return None

    monkeypatch.setattr(page_fetch, "search", no_results)
    response = reply(
        "tool_use",
        SimpleNamespace(type="tool_use", id="s", name="search_sfsu",
                        input={"query": "transcript fee", "site": "www"}),
        tool_call(PAGE, "r"),
    )
    steps = []
    timings = Timings()

    await claude_service._with_page_results(
        {"messages": []}, response, [PAGE], 0, [], steps, timings
    )

    assert [(s["label"], s["kind"]) for s in timings.stages] == [
        ("Searching sfsu.edu for “transcript fee”", "search"),
        ("Reading www.sfsu.edu/departments/registrar", "page"),
    ]

    assert steps == [
        {
            "label": "Searching sfsu.edu for “transcript fee”",
            "url": "https://www.sfsu.edu/search?search=transcript+fee",
            "ok": False,
        },
        {"label": "Reading www.sfsu.edu/departments/registrar", "url": PAGE, "ok": True},
    ]
