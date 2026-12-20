import pytest

from atrium.rag.chunking import chunk_text


def test_empty_text_has_no_chunks() -> None:
    assert chunk_text("   \n\n ") == []


def test_short_paragraphs_are_packed_together() -> None:
    chunks = chunk_text("alpha\n\nbeta\n\ngamma", size=100, overlap=10)
    assert chunks == ["alpha\n\nbeta\n\ngamma"]


def test_chunks_never_exceed_size() -> None:
    text = "\n\n".join(f"paragraph {i} " + "word " * 40 for i in range(30))
    chunks = chunk_text(text, size=300, overlap=50)
    assert len(chunks) > 1
    assert all(len(chunk) <= 300 for chunk in chunks)


def test_long_paragraph_uses_overlapping_windows() -> None:
    text = "".join(str(i % 10) for i in range(1000))
    chunks = chunk_text(text, size=400, overlap=100)
    assert all(len(chunk) <= 400 for chunk in chunks)
    assert chunks[0][-100:] == chunks[1][:100]
    assert "".join(c[:300] for c in chunks[:-1]) + chunks[-1] == text


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (100, 100), (100, -1)])
def test_invalid_parameters(size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        chunk_text("text", size=size, overlap=overlap)
