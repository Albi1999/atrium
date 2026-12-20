"""Chat service: runs the coordinator with ADK's Runner and turns ADK events into a simple
stream of UI events (tokens, tool activity, completion)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

from google.adk.agents import BaseAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService
from google.genai import types

logger = logging.getLogger(__name__)

APP_NAME = "atrium"
TITLE_KEY = "title"


@dataclass
class ChatEvent:
    type: Literal["session", "token", "tool_call", "tool_result", "error", "done"]
    data: dict[str, Any] = field(default_factory=dict)


def _text_of(event: Event) -> str:
    if not event.content or not event.content.parts:
        return ""
    return "".join(part.text or "" for part in event.content.parts if not part.thought)


class ChatService:
    def __init__(self, agent: BaseAgent, sessions: BaseSessionService, user_id: str) -> None:
        self._sessions = sessions
        self._user_id = user_id
        self._runner = Runner(app_name=APP_NAME, agent=agent, session_service=sessions)

    # ----------------------------------------------------------------- sessions
    async def list_sessions(self) -> list[dict[str, Any]]:
        response = await self._sessions.list_sessions(app_name=APP_NAME, user_id=self._user_id)
        sessions = [
            {
                "id": s.id,
                "title": (s.state or {}).get(TITLE_KEY) or "New conversation",
                "updated_at": s.last_update_time,
            }
            for s in response.sessions
        ]
        return sorted(sessions, key=lambda s: s["updated_at"], reverse=True)

    async def get_history(self, session_id: str) -> dict[str, Any] | None:
        session = await self._sessions.get_session(
            app_name=APP_NAME, user_id=self._user_id, session_id=session_id
        )
        if session is None:
            return None
        messages: list[dict[str, Any]] = []
        pending_tools: list[str] = []
        for event in session.events:
            if event.partial:
                continue
            pending_tools.extend(call.name for call in event.get_function_calls() if call.name)
            text = _text_of(event)
            if not text:
                continue
            role = "user" if event.author == "user" else "assistant"
            message: dict[str, Any] = {"role": role, "content": text, "timestamp": event.timestamp}
            if role == "assistant" and pending_tools:
                message["tools"] = pending_tools
                pending_tools = []
            messages.append(message)
        return {
            "id": session.id,
            "title": session.state.get(TITLE_KEY) or "New conversation",
            "messages": messages,
        }

    async def delete_session(self, session_id: str) -> None:
        await self._sessions.delete_session(
            app_name=APP_NAME, user_id=self._user_id, session_id=session_id
        )

    # --------------------------------------------------------------------- chat
    async def stream(self, message: str, session_id: str | None) -> AsyncIterator[ChatEvent]:
        state_delta = None
        if session_id is None:
            session = await self._sessions.create_session(app_name=APP_NAME, user_id=self._user_id)
            session_id = session.id
            state_delta = {TITLE_KEY: message.strip().splitlines()[0][:80]}
        yield ChatEvent("session", {"session_id": session_id})

        content = types.Content(role="user", parts=[types.Part(text=message)])
        streamed_text = False
        announced: set[str] = set()  # streaming repeats calls in the partial and final events
        try:
            async for event in self._runner.run_async(
                user_id=self._user_id,
                session_id=session_id,
                new_message=content,
                state_delta=state_delta,
                run_config=RunConfig(streaming_mode=StreamingMode.SSE),
            ):
                for call in event.get_function_calls():
                    key = call.id or f"{call.name}:{call.args}"
                    if key in announced:
                        continue
                    announced.add(key)
                    yield ChatEvent("tool_call", {"name": call.name, "args": call.args or {}})
                for response in event.get_function_responses():
                    yield ChatEvent("tool_result", {"name": response.name})

                text = _text_of(event)
                if not text:
                    continue
                if event.partial:
                    streamed_text = True
                    yield ChatEvent("token", {"text": text})
                elif not streamed_text:
                    # Providers without token streaming deliver one final message.
                    yield ChatEvent("token", {"text": text})
                else:
                    streamed_text = False  # The final event repeats what was streamed.
        except Exception as exc:
            logger.exception("Chat run failed")
            yield ChatEvent("error", {"message": _friendly_error(exc)})
        yield ChatEvent("done", {"session_id": session_id})


def _friendly_error(exc: Exception) -> str:
    text = str(exc)
    lowered = text.lower()
    # Checked first: billing errors often mention rate limits too ("move to a higher tier").
    if "402" in text or any(w in lowered for w in ("payment required", "credits", "billing")):
        return (
            "The model provider refused the request for billing reasons (no credits or no "
            "billing on this key's project). Use a key from a project on the free tier, top up "
            "credits, or switch CHAT_MODEL to another provider."
        )
    if "429" in text or "rate limit" in lowered or "quota" in lowered:
        return (
            "The model provider rate limit was reached (common on free tiers). "
            "Wait a minute and retry, or switch CHAT_MODEL to another provider."
        )
    if "api key" in lowered or "401" in text or "authentication" in lowered:
        return "The model provider rejected the API key. Check your .env file."
    return f"Something went wrong: {text[:300]}"
