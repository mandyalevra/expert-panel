"""Document chunking — 512-token segments with 50-token overlap.

Token counting is approximated via word count (~0.75 words per token for
English). For MVP this avoids loading a full tokenizer just to chunk.
The downstream embedding model (all-MiniLM-L6-v2) has a 256-token
max_seq_length and will truncate longer chunks at embed time, so the
embedding effectively summarizes the chunk's first ~190 words.
"""

from __future__ import annotations

import re

DEFAULT_CHUNK_TOKENS = 512
DEFAULT_OVERLAP_TOKENS = 50

# Conversion: 1 token ≈ 0.75 English words → words ≈ tokens * 0.75
_TOKEN_TO_WORD = 0.75


def _words(text: str) -> list[str]:
    return re.findall(r"\S+", text)


def chunk_text(
    text: str,
    *,
    chunk_tokens: int = DEFAULT_CHUNK_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> list[str]:
    """Split text into overlapping chunks.

    Returns a list of chunk strings, in order. Each chunk is a slice of
    consecutive words; overlapping chunks share `overlap_tokens` worth of
    words at their boundary.
    """
    if not text or not text.strip():
        return []

    words = _words(text)
    if not words:
        return []

    chunk_words = max(1, int(chunk_tokens * _TOKEN_TO_WORD))
    overlap_words = max(0, int(overlap_tokens * _TOKEN_TO_WORD))
    if overlap_words >= chunk_words:
        overlap_words = chunk_words // 4

    step = chunk_words - overlap_words
    chunks: list[str] = []
    i = 0
    while i < len(words):
        chunk = words[i : i + chunk_words]
        chunks.append(" ".join(chunk))
        if i + chunk_words >= len(words):
            break
        i += step
    return chunks
