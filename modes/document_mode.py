"""Document mode — upload PDF or text, retrieve excerpts, agents analyze.

Pipeline:
1. Parse the file (.pdf via pdfplumber, .txt as utf-8).
2. Chunk into ~512-token segments with 50-token overlap.
3. Index in an in-memory ChromaDB collection (all-MiniLM-L6-v2 embeddings).
4. Use the document's first ~500 chars as routing context.
5. Per agent, retrieve top-10 chunks against `{agent_name}: {primary_question}`.
6. Run all wired agents in parallel with a strict "use only excerpts" directive.
7. Synthesize.

Agents are told every claim must quote directly from the provided excerpts.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

from agents import router, synthesizer
from core.chunker import chunk_text
from core.embedder import DocumentStore
from core.retriever import retrieve_context

MODE_DIRECTIVE = """\
You have been provided with excerpts from one or more documents. \
Use ONLY these excerpts. Do not add information from outside the documents. \
Every claim must quote directly from the provided text — set the \
'evidence_quote' field to a verbatim substring of the excerpts and the \
'source' field to the excerpt label including the filename when shown \
(e.g. 'Excerpt 3 (briefing_2024.pdf)'). If excerpts from different documents \
disagree, surface the disagreement rather than picking one side. If the \
excerpts do not support a claim, do not make the claim."""


def _read_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n\n".join(
                (page.extract_text() or "") for page in pdf.pages
            )
    if ext == ".docx":
        import docx  # python-docx
        doc = docx.Document(path)
        parts: list[str] = []
        for para in doc.paragraphs:
            if para.text.strip():
                parts.append(para.text)
        # Capture text from tables too — common in policy briefings.
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts)
    if ext in (".txt", ".md", ""):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    raise ValueError(f"Unsupported file type: {ext} (expected .pdf, .docx, .txt, or .md)")


def _build_routing_input(combined_preview: str, user_query: str | None) -> str:
    head = combined_preview[:1500].strip()
    if user_query:
        return f"User query: {user_query}\n\nDocuments preview:\n{head}"
    return f"Documents preview:\n{head}"


def index_files(file_paths: list[str]) -> tuple[DocumentStore, list[dict[str, Any]], str]:
    """Read + chunk + embed N files into one ChromaDB store.

    Returns (store, per_file_meta, combined_preview).
    per_file_meta entries: {filename, chars, chunks, error?}
    combined_preview: concatenation of each file's first ~500 chars, used
    for routing.
    """
    store = DocumentStore()
    per_file: list[dict[str, Any]] = []
    preview_parts: list[str] = []

    for path in file_paths:
        filename = os.path.basename(path)
        try:
            text = _read_text(path)
        except Exception as e:
            per_file.append({"filename": filename, "chars": 0, "chunks": 0, "error": str(e)})
            continue
        if not text.strip():
            per_file.append({"filename": filename, "chars": 0, "chunks": 0, "error": "no text extracted"})
            continue

        chunks = chunk_text(text)
        if not chunks:
            per_file.append({"filename": filename, "chars": len(text), "chunks": 0, "error": "no chunks produced"})
            continue

        # Embed with per-chunk filename so retriever can surface it
        metadata = [
            {"filename": filename, "chunk_index_in_file": i}
            for i in range(len(chunks))
        ]
        store.add(chunks, metadata=metadata)
        per_file.append({"filename": filename, "chars": len(text), "chunks": len(chunks)})
        preview_parts.append(f"--- {filename} ---\n{text[:500].strip()}")

    combined_preview = "\n\n".join(preview_parts)
    return store, per_file, combined_preview


def index_text_corpus(
    items: list[tuple[str, str]],
) -> tuple[DocumentStore, list[dict[str, Any]], str]:
    """Same as index_files, but takes (filename, already-extracted text) pairs.

    Used when text has already been read and transformed (e.g. anonymized)
    so we don't re-read the original file from disk.
    """
    store = DocumentStore()
    per_file: list[dict[str, Any]] = []
    preview_parts: list[str] = []

    for filename, text in items:
        if not text.strip():
            per_file.append({"filename": filename, "chars": 0, "chunks": 0, "error": "no text extracted"})
            continue
        chunks = chunk_text(text)
        if not chunks:
            per_file.append({"filename": filename, "chars": len(text), "chunks": 0, "error": "no chunks produced"})
            continue
        metadata = [
            {"filename": filename, "chunk_index_in_file": i}
            for i in range(len(chunks))
        ]
        store.add(chunks, metadata=metadata)
        per_file.append({"filename": filename, "chars": len(text), "chunks": len(chunks)})
        preview_parts.append(f"--- {filename} ---\n{text[:500].strip()}")

    return store, per_file, "\n\n".join(preview_parts)


async def run(
    file_paths: list[str] | str,
    *,
    user_query: str | None = None,
    chunks_per_agent: int = 10,
    verbose: bool = True,
) -> dict[str, Any]:
    # Tolerate single-path callers from earlier code.
    if isinstance(file_paths, str):
        file_paths = [file_paths]

    store, per_file, combined_preview = index_files(file_paths)
    total_chunks = sum(f["chunks"] for f in per_file)
    successful = [f for f in per_file if f["chunks"] > 0]
    if not successful:
        raise ValueError(f"No text extracted from any of {len(file_paths)} files")

    if verbose:
        for f in per_file:
            if f.get("error"):
                print(f"  ⚠ {f['filename']}: {f['error']}")
            else:
                print(f"  • {f['filename']}: {f['chars']} chars → {f['chunks']} chunks")
        print(f"  → {total_chunks} chunks indexed across {len(successful)} document(s)")

    routing_input = _build_routing_input(combined_preview, user_query)
    decision = router.route(routing_input)
    primary = user_query or decision.primary_question

    # Per-agent retrieval: each agent's name biases which chunks rank highest.
    # Top chunks may come from any of the N indexed documents.
    contexts: dict[str, str] = {}
    for agent_key in decision.agents_to_invoke:
        if agent_key not in router.WIRED_AGENTS:
            continue
        agent_query = f"{agent_key} perspective: {primary}"
        contexts[agent_key] = retrieve_context(store, agent_query, k=chunks_per_agent)

    if user_query:
        decision.primary_question = user_query

    responses = await router.dispatch(
        decision,
        contexts=contexts,
        mode_directive=MODE_DIRECTIVE,
        verbose=verbose,
    )
    synthesis = synthesizer.synthesize(decision.primary_question, responses)
    return {
        "mode": "document",
        "decision": decision,
        "responses": responses,
        "synthesis": synthesis,
        "source_files": file_paths,
        "per_file": per_file,
        "chunks_indexed": total_chunks,
    }


def run_sync(file_paths: list[str] | str, **kwargs: Any) -> dict[str, Any]:
    return asyncio.run(run(file_paths, **kwargs))
