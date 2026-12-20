"""Chat endpoints. Answers are streamed with Server-Sent Events."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from atrium.api.deps import get_container
from atrium.container import Container

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    session_id: str | None = None


@router.post("/chat")
async def chat(body: ChatRequest, c: Container = Depends(get_container)) -> EventSourceResponse:
    async def events() -> AsyncIterator[dict]:
        async for event in c.chat.stream(body.message, body.session_id):
            yield {"event": event.type, "data": json.dumps(event.data, default=str)}

    return EventSourceResponse(events())


@router.get("/sessions")
async def list_sessions(c: Container = Depends(get_container)) -> list[dict]:
    return await c.chat.list_sessions()


@router.get("/sessions/{session_id}")
async def get_session(session_id: str, c: Container = Depends(get_container)) -> dict:
    history = await c.chat.get_history(session_id)
    if history is None:
        raise HTTPException(404, "Session not found")
    return history


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str, c: Container = Depends(get_container)) -> None:
    await c.chat.delete_session(session_id)
