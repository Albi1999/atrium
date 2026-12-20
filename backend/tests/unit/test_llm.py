import pytest
from google.adk.models import Gemini
from google.adk.models.lite_llm import LiteLlm

from atrium.llm import build_model, is_local, provider_of


@pytest.mark.parametrize(
    ("model", "provider", "local"),
    [
        ("gemini/gemini-flash-latest", "gemini", False),
        ("ollama_chat/llama3.1", "ollama_chat", True),
        ("openai/gpt-4o-mini", "openai", False),
        ("anthropic/claude-sonnet", "anthropic", False),
        ("gpt-4o-mini", "openai", False),  # LiteLLM default provider
    ],
)
def test_provider_detection(model: str, provider: str, local: bool) -> None:
    assert provider_of(model) == provider
    assert is_local(model) is local


def test_gemini_uses_native_adk_client() -> None:
    model = build_model("gemini/gemini-flash-latest")
    assert isinstance(model, Gemini)
    assert model.model == "gemini-flash-latest"


@pytest.mark.parametrize("name", ["ollama_chat/llama3.1", "openai/gpt-4o-mini"])
def test_other_providers_go_through_litellm(name: str) -> None:
    model = build_model(name)
    assert isinstance(model, LiteLlm)
    assert model.model == name
