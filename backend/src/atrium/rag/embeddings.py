"""Embedding generation through LiteLLM, so any embedding provider can be used."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence

import litellm
import numpy as np

EmbedFn = Callable[[Sequence[str]], Awaitable[np.ndarray]]

_BATCH_SIZE = 64
_MAX_RETRIES = 4


def _normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype(np.float32)


def make_embedder(model: str) -> EmbedFn:
    """Return an async function that embeds texts into L2-normalized float32 vectors.

    Requests are batched and retried with exponential backoff, which matters on free
    tiers where rate limits (HTTP 429) are common.
    """

    async def embed(texts: Sequence[str]) -> np.ndarray:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _BATCH_SIZE):
            batch = list(texts[start : start + _BATCH_SIZE])
            for attempt in range(_MAX_RETRIES):
                try:
                    response = await litellm.aembedding(model=model, input=batch)
                    break
                except litellm.RateLimitError:
                    if attempt == _MAX_RETRIES - 1:
                        raise
                    await asyncio.sleep(2**attempt * 5)
            vectors.extend(item["embedding"] for item in response.data)
        if not vectors:
            return np.zeros((0, 0), dtype=np.float32)
        return _normalize(np.asarray(vectors, dtype=np.float32))

    return embed
