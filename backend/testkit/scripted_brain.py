"""A rule-based stand-in for an LLM that drives Atrium's real agents deterministically.

It decides which specialist or tool to call from keywords, then answers with the tool
output. Every other part of the system (ADK runner, AgentTool delegation, MCP transport,
RAG search, workflow, SSE streaming, UI) runs for real. Used by the e2e suite and the
offline demo server.
"""

from __future__ import annotations

from google.adk.models import LlmRequest
from google.genai import types

from testkit.fakes import call

WORKSPACE_WORDS = ("email", "mail", "inbox", "calendar", "meeting", "today", "schedule", "task")
FILES_WORDS = ("note", "file", "document", "doc", "budget", "rollout", "retention", "interview")


def _turn(request: LlmRequest) -> tuple[str, list[types.FunctionResponse]]:
    """Return the latest user text and the function responses received after it."""
    text, responses = "", []
    for content in request.contents:
        for part in content.parts or []:
            if content.role == "user" and part.text:
                text, responses = part.text, []
            elif part.function_response:
                responses.append(part.function_response)
    return text, responses


def _result_text(response: types.FunctionResponse) -> str:
    payload = response.response or {}
    if "result" in payload:
        return str(payload["result"])
    if content := payload.get("content"):
        return "\n".join(item.get("text", "") for item in content)
    return str(payload)


def _bulletize(text: str) -> str:
    """Turn the fake server's "Message ID: ..." blocks into one readable bullet each."""
    lines, out = text.splitlines(), []
    for line in lines:
        if line.startswith("Message ID:"):
            out.append("-")
        elif line.startswith(("From:", "Subject:")) and out and out[-1].startswith("-"):
            value = line.split(":", 1)[1].strip()
            out[-1] += (
                f" **{value}**" if line.startswith("Subject") else f" {value.split(' <')[0]}:"
            )
        elif not line.startswith(("Date:", "Labels:")):
            out.append(line)
    return "\n".join(out)


def _instruction(request: LlmRequest) -> str:
    return str(request.config.system_instruction or "")


def reply(request: LlmRequest) -> str | types.Part:
    instruction = _instruction(request)
    text, responses = _turn(request)
    lowered = text.lower()

    if "You are Atrium" in instruction:  # coordinator
        if not responses:
            if any(w in lowered for w in FILES_WORDS) and "files_agent" in instruction:
                return call("files_agent", request=text)
            if any(w in lowered for w in WORKSPACE_WORDS) and "workspace_agent" in instruction:
                return call("workspace_agent", request=text)
            return "Hello! I can help with your email, calendar, tasks and local files."
        return "\n\n".join(_result_text(r) for r in responses)

    if "Google Workspace specialist" in instruction:
        if not responses:
            if "calendar" in lowered or "meeting" in lowered or "today" in lowered:
                return call("get_events", user_google_email="me", max_results=10)
            if "task" in lowered:
                return call("list_tasks", user_google_email="me")
            return call("search_gmail_messages", user_google_email="me", query="is:unread")
        return "From Google Workspace:\n\n" + _bulletize(_result_text(responses[0]))

    if "local files specialist" in instruction:
        if not responses:
            return call("search_knowledge", query=text)
        result = (responses[0].response or {}).get("results") or []
        if not result:
            return "I could not find anything about that in your files."
        best = result[0]
        return f"From `{best['path'].rsplit('/', 1)[-1]}`:\n\n> {best['text'][:400]}"

    for scout, tool in (
        ("calendar tools", "get_events"),
        ("Gmail tools", "search_gmail_messages"),
        ("Google Tasks tools", "list_tasks"),
    ):
        if scout in instruction:
            if not responses:
                args = (
                    {"query": "newer_than:1d -category:promotions"}
                    if tool.startswith("search")
                    else {}
                )
                return call(tool, user_google_email="me", **args)
            return _result_text(responses[0])

    if "daily briefing" in instruction:  # report writer
        material = instruction.split("## Calendar", 1)[-1].split("Write a short", 1)[0]
        return "# Your daily briefing\n\n## Calendar" + _bulletize(material)[:4000]

    return "OK"
