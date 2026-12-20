from pathlib import Path
from types import SimpleNamespace

import litellm
import numpy as np
import pytest
from docx import Document

from atrium.rag import embeddings
from atrium.rag.embeddings import make_embedder
from atrium.rag.loaders import extract_text, is_supported


def _response(vectors):
    return SimpleNamespace(data=[{"embedding": v} for v in vectors])


async def test_embedder_batches_and_normalizes(monkeypatch) -> None:
    calls: list[int] = []

    async def fake_aembedding(model, input):
        calls.append(len(input))
        return _response([[3.0, 4.0] for _ in input])

    monkeypatch.setattr(litellm, "aembedding", fake_aembedding)
    vectors = await make_embedder("gemini/x")([f"t{i}" for i in range(130)])

    assert calls == [64, 64, 2]
    assert vectors.shape == (130, 2) and vectors.dtype == np.float32
    np.testing.assert_allclose(vectors[0], [0.6, 0.8])


async def test_embedder_retries_rate_limits(monkeypatch) -> None:
    attempts = {"n": 0}
    sleeps: list[float] = []

    async def flaky(model, input):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise litellm.RateLimitError("slow down", llm_provider="gemini", model=model)
        return _response([[1.0, 0.0]])

    async def no_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(litellm, "aembedding", flaky)
    monkeypatch.setattr(embeddings.asyncio, "sleep", no_sleep)
    vectors = await make_embedder("gemini/x")(["hello"])
    assert attempts["n"] == 3 and sleeps == [5, 10]
    assert vectors.shape == (1, 2)


async def test_embedder_gives_up_after_max_retries(monkeypatch) -> None:
    async def always_limited(model, input):
        raise litellm.RateLimitError("quota", llm_provider="gemini", model=model)

    async def no_sleep(_):
        return None

    monkeypatch.setattr(litellm, "aembedding", always_limited)
    monkeypatch.setattr(embeddings.asyncio, "sleep", no_sleep)
    with pytest.raises(litellm.RateLimitError):
        await make_embedder("gemini/x")(["hello"])


async def test_embedder_handles_empty_input() -> None:
    assert (await make_embedder("gemini/x")([])).shape == (0, 0)


def _minimal_pdf(text: str) -> bytes:
    """Build a valid one-page PDF (with a correct xref table) containing ``text``."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%sendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)
    return bytes(out)


def test_extracts_pdf_with_page_markers(tmp_path: Path) -> None:
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(_minimal_pdf("Quarterly revenue grew 18 percent"))
    text = extract_text(pdf)
    assert text.startswith("[page 1]")
    assert "Quarterly revenue grew 18 percent" in text


def test_extracts_docx(tmp_path: Path) -> None:
    document = Document()
    document.add_paragraph("Meeting notes")
    document.add_paragraph("Decision: ship on Friday")
    path = tmp_path / "notes.docx"
    document.save(path)
    assert extract_text(path) == "Meeting notes\nDecision: ship on Friday"


def test_unreadable_files_return_empty_text(tmp_path: Path) -> None:
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    assert extract_text(broken) == ""


@pytest.mark.parametrize(
    ("name", "supported"),
    [("a.md", True), ("b.PDF", True), ("c.py", True), ("d.png", False), ("e.zip", False)],
)
def test_supported_extensions(name: str, supported: bool) -> None:
    assert is_supported(Path(name)) is supported
