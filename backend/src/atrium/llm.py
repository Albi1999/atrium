"""Model factory.

Gemini models use ADK's native integration; every other provider goes through LiteLLM,
so any provider can be used by changing a single environment variable:

* ``gemini/gemini-flash-latest``   (free tier with a Google AI Studio key, ``GEMINI_API_KEY``)
* ``ollama_chat/llama3.1``         (fully local, no key)
* ``openai/gpt-4o-mini``           (``OPENAI_API_KEY``)
* ``anthropic/claude-...``         (``ANTHROPIC_API_KEY``)
"""

from __future__ import annotations

from google.adk.models import BaseLlm, Gemini
from google.adk.models.lite_llm import LiteLlm

PROVIDER_KEYS: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

LOCAL_PROVIDERS = {"ollama", "ollama_chat", "lm_studio", "hosted_vllm"}


def provider_of(model: str) -> str:
    """Return the LiteLLM provider prefix of a model string (``gemini/x`` -> ``gemini``)."""
    return model.split("/", 1)[0] if "/" in model else "openai"


def is_local(model: str) -> bool:
    return provider_of(model) in LOCAL_PROVIDERS


def build_model(model: str) -> BaseLlm:
    """Build an ADK model for a LiteLLM-style model string (``provider/name``)."""
    if provider_of(model) == "gemini":
        # Native client: reads GEMINI_API_KEY (or GOOGLE_API_KEY) from the environment.
        return Gemini(model=model.split("/", 1)[1])
    return LiteLlm(model=model)
