"""Endpoints to manage the local folders indexed for RAG."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from atrium.api.deps import get_container
from atrium.container import Container

router = APIRouter(prefix="/folders", tags=["knowledge"])

_background: set[asyncio.Task] = set()


def _index_in_background(c: Container, folder_id: int) -> None:
    task = asyncio.create_task(c.knowledge.index_folder(folder_id))
    _background.add(task)
    task.add_done_callback(_background.discard)


class FolderRequest(BaseModel):
    path: str


@router.get("")
def list_folders(c: Container = Depends(get_container)) -> list[dict]:
    return c.knowledge.list_folders()


@router.post("", status_code=201)
async def add_folder(body: FolderRequest, c: Container = Depends(get_container)) -> dict:
    try:
        folder = c.knowledge.add_folder(body.path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    _index_in_background(c, folder["id"])
    return folder


@router.post("/{folder_id}/reindex", status_code=202)
async def reindex_folder(folder_id: int, c: Container = Depends(get_container)) -> dict:
    _index_in_background(c, folder_id)
    return {"status": "indexing"}


@router.delete("/{folder_id}", status_code=204)
def remove_folder(folder_id: int, c: Container = Depends(get_container)) -> None:
    c.knowledge.remove_folder(folder_id)
