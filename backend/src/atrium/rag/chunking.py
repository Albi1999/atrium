"""Splitting documents into overlapping chunks for embedding."""

from __future__ import annotations

import re

_PARAGRAPH = re.compile(r"\n\s*\n")


def chunk_text(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    """Split ``text`` into chunks of at most ``size`` characters.

    Paragraph boundaries are preferred and small paragraphs are packed together. A
    paragraph longer than ``size`` is cut with a sliding window whose windows share
    ``overlap`` characters, so a sentence cut at a boundary is still retrievable.
    """
    if size <= 0:
        raise ValueError("size must be positive")
    if not 0 <= overlap < size:
        raise ValueError("overlap must be in [0, size)")

    pieces: list[str] = []
    for paragraph in _PARAGRAPH.split(text.strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            pieces.append(paragraph)
        else:
            step = size - overlap
            pieces.extend(paragraph[i : i + size] for i in range(0, len(paragraph) - overlap, step))

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks
