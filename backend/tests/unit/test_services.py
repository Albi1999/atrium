"""Pure helpers of the chat, report and scheduler services."""

import pytest
from google.adk.events import Event
from google.genai import types

from atrium.config import Settings
from atrium.services.chat import _friendly_error, _text_of
from atrium.services.reports import _title_of
from atrium.services.scheduler import JOB_ID, build_scheduler, next_run


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("429 RESOURCE_EXHAUSTED", "rate limit"),
        ("You exceeded your current quota", "rate limit"),
        (
            "402 Payment Required. RESOURCE_EXHAUSTED: Your prepayment credits are depleted. "
            "Adding funds can also move you to a higher tier with higher rate limits.",
            "billing",
        ),
        ("Invalid API key provided", "API key"),
        ("401 Unauthorized", "API key"),
        ("boom", "Something went wrong: boom"),
    ],
)
def test_friendly_errors(error: str, expected: str) -> None:
    assert expected in _friendly_error(RuntimeError(error))


def test_text_of_skips_model_thoughts() -> None:
    event = Event(
        author="atrium",
        content=types.Content(
            role="model",
            parts=[types.Part(text="thinking...", thought=True), types.Part(text="Answer")],
        ),
    )
    assert _text_of(event) == "Answer"
    assert _text_of(Event(author="atrium")) == ""


@pytest.mark.parametrize(
    ("markdown", "title"),
    [
        ("# Busy Monday\n\nText", "Busy Monday"),
        ("Intro line\n## Section\n# Real title", "Real title"),
        ("No heading at all\nsecond line", "No heading at all"),
    ],
)
def test_report_title_extraction(markdown: str, title: str) -> None:
    assert _title_of(markdown) == title


class _Reports:
    def start(self, trigger: str) -> int:
        return 1


async def test_scheduler_registers_daily_job_in_user_timezone() -> None:
    settings = Settings(_env_file=None, report_time="06:45", timezone="Europe/Rome")
    scheduler = build_scheduler(settings, _Reports())
    scheduler.start(paused=True)
    try:
        job = scheduler.get_job(JOB_ID)
        assert str(job.trigger) == "cron[hour='6', minute='45']"
        assert str(job.trigger.timezone) == "Europe/Rome"
        assert next_run(scheduler).endswith(("+01:00", "+02:00"))
    finally:
        scheduler.shutdown(wait=False)


def test_scheduler_without_reports_has_no_job() -> None:
    scheduler = build_scheduler(Settings(_env_file=None, report_enabled=False), _Reports())
    assert scheduler.get_job(JOB_ID) is None
    assert next_run(scheduler) is None


async def test_streamed_tool_calls_are_announced_once() -> None:
    """With SSE streaming a call shows up in a partial event and again in the final one."""
    from google.adk.agents import LlmAgent
    from google.adk.events import Event
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    from atrium.services.chat import ChatService

    call = types.Part(
        function_call=types.FunctionCall(id="c1", name="workspace_agent", args={"request": "x"})
    )

    class _Runner:
        async def run_async(self, **_: object):
            for partial in (True, False):
                yield Event(author="atrium", partial=partial, content=types.Content(parts=[call]))

    chat = ChatService(LlmAgent(name="atrium"), InMemorySessionService(), user_id="tester")
    chat._runner = _Runner()
    events = [e async for e in chat.stream("hi", None)]
    assert [e.data["name"] for e in events if e.type == "tool_call"] == ["workspace_agent"]
