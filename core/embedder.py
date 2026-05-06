"""ChromaDB-backed in-memory document store using all-MiniLM-L6-v2 embeddings.

Each call to DocumentStore() creates a fresh ephemeral collection — no
persistence on disk. Chunks can be added across multiple add() calls
(multi-file ingestion); each chunk gets a uuid id so calls don't collide.
Embeddings are computed by the SentenceTransformer model that ChromaDB
integrates with directly.
"""

from __future__ import annotations

import uuid
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction


EMBED_MODEL = "all-MiniLM-L6-v2"


class DocumentStore:
    def __init__(self, *, collection_name: str | None = None):
        self._client = chromadb.EphemeralClient()
        self._embedder = SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL)
        name = collection_name or f"expert_panel_{uuid.uuid4().hex[:8]}"
        self._collection = self._client.create_collection(
            name=name,
            embedding_function=self._embedder,
        )

    def add(self, chunks: list[str], *, metadata: list[dict[str, Any]] | None = None) -> None:
        """Add chunks to the collection. Safe to call repeatedly with new docs.

        Each chunk gets a uuid-based id so multiple add() calls (multi-file
        ingestion) don't collide on chunk ids.
        """
        if not chunks:
            return
        existing = self._collection.count()
        ids = [uuid.uuid4().hex for _ in chunks]
        if metadata is None:
            metadata = [{"chunk_index": existing + i} for i in range(len(chunks))]
        self._collection.add(ids=ids, documents=chunks, metadatas=metadata)

    def query(self, query_text: str, *, k: int = 10) -> list[dict[str, Any]]:
        """Return the top-k most relevant chunks with metadata + score."""
        if self._collection.count() == 0:
            return []
        n = min(k, self._collection.count())
        result = self._collection.query(query_texts=[query_text], n_results=n)
        docs = result.get("documents", [[]])[0]
        metas = result.get("metadatas", [[]])[0]
        dists = result.get("distances", [[]])[0]
        return [
            {"text": doc, "metadata": meta, "distance": dist}
            for doc, meta, dist in zip(docs, metas, dists)
        ]

    @property
    def count(self) -> int:
        return self._collection.count()
