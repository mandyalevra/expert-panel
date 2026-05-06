"""Retrieval helpers — turn ChromaDB hits into context strings agents can use."""

from __future__ import annotations

from core.embedder import DocumentStore


def retrieve_context(store: DocumentStore, query: str, *, k: int = 10) -> str:
    """Return top-k chunks formatted as a single context block.

    Each excerpt is numbered AND labeled with its source filename when
    multiple documents are loaded, so agents can quote like
    'Excerpt 3 (briefing_2024.pdf)'.
    """
    hits = store.query(query, k=k)
    if not hits:
        return ""
    blocks: list[str] = []
    for i, hit in enumerate(hits, 1):
        meta = hit.get("metadata", {}) or {}
        fn = meta.get("filename")
        idx = meta.get("chunk_index", i - 1)
        if fn:
            label = f"Excerpt {i} ({fn})"
        else:
            label = f"Excerpt {i} | chunk_index={idx}"
        blocks.append(f"[{label}]\n{hit['text']}")
    return "\n\n".join(blocks)
