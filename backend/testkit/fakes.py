"""Offline stand-ins for model providers."""

from __future__ import annotations

import hashlib
import re
from collections.abc import AsyncGenerator, Callable, Sequence

import numpy as np
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

DIM = 128

Reply = Callable[[LlmRequest], "str | types.Part"]


async def fake_embed(texts: Sequence[str]) -> np.ndarray:
    """Deterministic bag-of-words embedding: texts sharing words get similar vectors."""
    matrix = np.zeros((len(texts), DIM), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in re.findall(r"\w+", text.lower()):
            bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM
            matrix[row, bucket] += 1.0
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class FakeLlm(BaseLlm):
    """A model whose reply is a function of the request: text or a function call."""

    model: str = "fake"
    reply: Reply = lambda _: "Hello from the fake model."

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        result = self.reply(llm_request)
        part = result if isinstance(result, types.Part) else types.Part(text=result)
        words = sum(len(str(c.parts)) for c in llm_request.contents) // 4
        yield LlmResponse(
            content=types.Content(role="model", parts=[part]),
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=words, candidates_token_count=len(str(result)) // 4
            ),
        )


def has_function_response(request: LlmRequest) -> bool:
    return any(
        part.function_response for content in request.contents for part in content.parts or []
    )


def function_responses(request: LlmRequest) -> list[types.FunctionResponse]:
    return [
        part.function_response
        for content in request.contents
        for part in content.parts or []
        if part.function_response
    ]


def call(name: str, **args) -> types.Part:
    return types.Part.from_function_call(name=name, args=args)
