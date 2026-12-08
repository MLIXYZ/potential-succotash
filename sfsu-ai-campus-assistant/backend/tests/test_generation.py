from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services import claude_service
from app.services.claude_service import CAMPUS_TZ, resolve_timezone, system_prompt


@pytest.mark.parametrize("name", [None, "", "Not/AZone", "../../etc/passwd", "UTC\x00", "a" * 64])
def test_bad_timezones_fall_back_to_campus(name):
    assert resolve_timezone(name) == CAMPUS_TZ


def test_valid_timezone_is_used():
    assert resolve_timezone("Asia/Tokyo").key == "Asia/Tokyo"


def test_system_prompt_uses_the_students_date():
    # 11pm Dec 2 in San Francisco is already Dec 3 in Tokyo.
    instant = datetime(2026, 12, 3, 7, 0, tzinfo=timezone.utc)
    assert "Wednesday, December 2, 2026, America/Los_Angeles" in system_prompt(CAMPUS_TZ, instant)
    tokyo = system_prompt(resolve_timezone("Asia/Tokyo"), instant)
    assert "Thursday, December 3, 2026, Asia/Tokyo" in tokyo
    assert "campus is in San Francisco" in tokyo


def test_check_config(monkeypatch):
    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("CLAUDE_MODEL", raising=False)
    with pytest.raises(RuntimeError, match="CLAUDE_MODEL"):
        claude_service.check_config()
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    claude_service.check_config()


async def test_live_request_shape(monkeypatch):
    """The live path sends numbered documents and the student's date, without
    calling the real API."""
    sent = {}

    class FakeClient:
        def __init__(self, **kwargs):
            sent["client"] = kwargs
            self.messages = SimpleNamespace(create=self.create)

        async def create(self, **kwargs):
            sent["request"] = kwargs
            return SimpleNamespace(
                stop_reason=sent.get("stop_reason", "end_turn"),
                content=[
                    SimpleNamespace(type="thinking", thinking=""),
                    SimpleNamespace(type="text", text=sent.get("text", "Answer [1]")),
                ],
            )

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(claude_service, "AsyncAnthropic", FakeClient)

    docs = [{"title": "Calendar", "source": "https://x.sfsu.edu/cal", "content": "Fall begins"}]
    answer = await claude_service.generate_answer("When?", docs, "Asia/Tokyo")

    assert answer == "Answer [1]"
    req = sent["request"]
    assert req["model"] == "claude-haiku-5-5"
    assert req["max_tokens"] == claude_service.MAX_OUTPUT_TOKENS
    assert req["output_config"] == {"effort": "low"}
    # The fixed instructions are cached; the date, which varies, comes after.
    fixed, date = req["system"]
    assert fixed["cache_control"] == {"type": "ephemeral"}
    assert "Asia/Tokyo" not in fixed["text"]
    assert "Asia/Tokyo" in date["text"] and "cache_control" not in date
    assert fixed["text"] + "\n" + date["text"] == claude_service.system_prompt(
        resolve_timezone("Asia/Tokyo")
    )
    content = req["messages"][0]["content"]
    assert "[1] Calendar\nSource: https://x.sfsu.edu/cal" in content
    assert content.endswith("Student question: When?")

    history = [
        {"role": "assistant", "content": "orphan"},
        {"role": "user", "content": "Where is mwc"},
        {"role": "assistant", "content": "MWC is the Mashouf Wellness Center [1]."},
    ]
    await claude_service.generate_answer("Does it have a pool?", docs, None, history)
    messages = sent["request"]["messages"]
    assert messages[:2] == [
        {"role": "user", "content": "Where is mwc"},
        {"role": "assistant", "content": "MWC is the Mashouf Wellness Center."},
    ]
    assert messages[2]["content"].endswith("Student question: Does it have a pool?")

    sent["text"] = "Does the Mashouf Wellness Center have a pool?"
    rewritten = await claude_service.standalone_question("Does it have a pool?", history)
    assert rewritten == "Does the Mashouf Wellness Center have a pool?"
    prompt = sent["request"]["messages"][0]["content"]
    assert "Assistant: MWC is the Mashouf Wellness Center" in prompt
    assert prompt.endswith("Latest question: Does it have a pool?")

    sent.pop("request")
    assert await claude_service.standalone_question("Where is mwc", []) == "Where is mwc"
    assert "request" not in sent


@pytest.mark.parametrize(
    "stop_reason,text,expected",
    [
        ("max_tokens", "Partial answer", "Partial answer" + claude_service.TRUNCATED_NOTE),
        ("refusal", "", "Sorry, I can't help"),
        ("end_turn", "   ", "Sorry, I can't help"),
    ],
)
async def test_live_stop_reasons(monkeypatch, stop_reason, text, expected):
    class FakeClient:
        def __init__(self, **kwargs):
            self.messages = SimpleNamespace(create=self.create)

        async def create(self, **kwargs):
            return SimpleNamespace(
                stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
            )

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(claude_service, "AsyncAnthropic", FakeClient)
    answer = await claude_service.generate_answer("q", [])
    assert answer.startswith(expected)
