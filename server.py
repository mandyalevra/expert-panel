"""FastAPI server — wraps the existing modes/agents/evals pipeline as
HTTP + SSE endpoints for the React frontend.

Run:
    .venv/bin/uvicorn server:app --reload --port 8000

Endpoints:
    GET  /api/health
    POST /api/route             preview RoutingDecision (JSON)
    POST /api/upload            multipart single file → returns token
    POST /api/panel/stream      SSE stream of the full pipeline

SSE events emitted (all modes share the schema):
    routing        — RoutingDecision
    agent_start    — {agent}
    agent_done     — {agent, response}            (question/document/search)
    extracted      — {expert_id, claims}          (interview only)
    clusters       — {clusters}                   (interview only)
    synthesis      — {synthesis}
    eval           — {stats, claim_evals, contradictions}
    complete       — {}
    error          — {message}
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from dataclasses import asdict, is_dataclass
from typing import Any, AsyncIterator, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from agents import router as agent_router
from agents import synthesizer as agent_synthesizer
from agents.base import AgentResponse
from core import limits
from core.anonymizer import anonymize_corpus
from core.chunker import chunk_text
from core.embedder import DocumentStore
from core.retriever import retrieve_context
from evals import calibration, faithfulness
from modes import (
    document_mode,
    interview_mode,
    question_mode,
    search_mode,
)

load_dotenv(override=True)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = FastAPI(title="The Expert Panel API", version="0.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------------------------------------------------------------
# Schemas
# ----------------------------------------------------------------------

class RouteRequest(BaseModel):
    query: str
    anthropic_api_key: Optional[str] = None


class PanelRequest(BaseModel):
    mode: str = Field(..., description="question | document | search | interview")
    query: str = ""
    agents_active: Optional[List[str]] = None
    use_live_search: bool = True
    file_tokens: List[str] = []
    categories: Optional[List[str]] = None  # interview mode
    anonymize: bool = True
    # BYOK — caller-supplied keys. If anthropic_api_key is set, demo limits
    # are bypassed (the visitor is paying). perplexity_api_key is required
    # for search mode in BYOK; otherwise we use the server's env var.
    anthropic_api_key: Optional[str] = None
    perplexity_api_key: Optional[str] = None


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def _to_json(obj: Any) -> Any:
    """Recursively coerce dataclasses/pydantic/sets into JSON-friendly types."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if is_dataclass(obj):
        return _to_json(asdict(obj))
    if isinstance(obj, dict):
        return {k: _to_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_to_json(v) for v in obj]
    if hasattr(obj, "to_dict"):
        return _to_json(obj.to_dict())
    return str(obj)


def _decision_to_dict(d: agent_router.RoutingDecision) -> dict[str, Any]:
    return {
        "input_mode": d.input_mode,
        "agents_to_invoke": d.agents_to_invoke,
        "primary_question": d.primary_question,
        "search_queries": d.search_queries,
        "domain": d.domain,
    }


def _filter_active(
    decision: agent_router.RoutingDecision,
    active: list[str] | None,
) -> list[str]:
    """Router's choice ∩ user-active toggles, with min-2 fallback."""
    base = [a for a in decision.agents_to_invoke if a in agent_router.WIRED_AGENTS]
    if active:
        active_set = {a.lower() for a in active}
        filtered = [a for a in base if a in active_set]
    else:
        filtered = base
    if len(filtered) < 2:
        # Pad from active set, then from default order, until we hit 2
        order = (active or []) + ["engineer", "finance", "policy", "tech", "academia"]
        for a in order:
            a = a.lower()
            if a in agent_router.WIRED_AGENTS and a not in filtered:
                filtered.append(a)
                if len(filtered) >= 2:
                    break
    return filtered


def _sse(event: str, data: Any) -> dict[str, str]:
    return {"event": event, "data": json.dumps(_to_json(data))}


# ----------------------------------------------------------------------
# Endpoints
# ----------------------------------------------------------------------

@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "server_anthropic_key_present": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "server_perplexity_key_present": bool(os.environ.get("PERPLEXITY_API_KEY")),
        "wired_agents": sorted(agent_router.WIRED_AGENTS),
        "demo_limits": limits.status(),
    }


def _extract_client_ip(request: "Request") -> str:
    """Best-effort client IP for rate-limiting. Behind Cloud Run / Vercel
    proxies, X-Forwarded-For is the truth; the connection peer is the
    proxy. Take the first hop in X-Forwarded-For, fall back to peer."""
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.post("/api/route")
async def preview_route(req: RouteRequest) -> dict[str, Any]:
    if not req.query.strip():
        raise HTTPException(400, "query is empty")
    decision = await asyncio.to_thread(
        agent_router.route, req.query, api_key=req.anthropic_api_key
    )
    return _decision_to_dict(decision)


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)) -> dict[str, Any]:
    suffix = os.path.splitext(file.filename or "")[1] or ".bin"
    if suffix.lower() not in (".pdf", ".docx", ".txt", ".md"):
        raise HTTPException(400, f"Unsupported file type: {suffix} (expected .pdf, .docx, .txt, or .md)")
    token = uuid.uuid4().hex
    path = os.path.join(UPLOAD_DIR, f"{token}{suffix}")
    content = await file.read()
    if not content:
        raise HTTPException(400, "empty file")
    with open(path, "wb") as f:
        f.write(content)
    return {
        "token": token,
        "filename": file.filename,
        "size_bytes": len(content),
    }


def _path_for_token(token: str) -> str:
    for fn in os.listdir(UPLOAD_DIR):
        if fn.startswith(token):
            return os.path.join(UPLOAD_DIR, fn)
    raise HTTPException(404, f"upload token {token} not found")


# ----------------------------------------------------------------------
# Streaming pipelines
# ----------------------------------------------------------------------

async def _run_agents_streaming(
    selected: list[str],
    question: str,
    *,
    contexts: dict[str, str] | None = None,
    mode_directive: str | None = None,
    api_key: str | None = None,
) -> AsyncIterator[tuple[str, AgentResponse]]:
    """Like asyncio.gather but yields each (agent, response) as it completes."""
    contexts = contexts or {}

    async def _one(a: str) -> tuple[str, AgentResponse]:
        fn = agent_router.AGENT_DISPATCH[a]
        response = await asyncio.to_thread(
            fn, question, contexts.get(a), mode_directive, api_key
        )
        return a, response

    pending = {asyncio.create_task(_one(a)): a for a in selected}
    while pending:
        done, _ = await asyncio.wait(
            pending.keys(), return_when=asyncio.FIRST_COMPLETED
        )
        for task in done:
            del pending[task]
            yield task.result()


async def _stream_question_or_search_or_document(
    mode: str,
    decision: agent_router.RoutingDecision,
    selected: list[str],
    *,
    contexts: dict[str, str] | None,
    mode_directive: str | None,
    source_text_for_eval: str | None,
    api_key: str | None,
) -> AsyncIterator[dict[str, str]]:
    yield _sse("routing", _decision_to_dict(decision))

    for a in selected:
        yield _sse("agent_start", {"agent": a})

    responses: list[AgentResponse] = []
    async for agent_key, response in _run_agents_streaming(
        selected, decision.primary_question,
        contexts=contexts, mode_directive=mode_directive, api_key=api_key,
    ):
        responses.append(response)
        yield _sse("agent_done", {"agent": agent_key, "response": response.to_dict()})

    # Synthesis (sync, run in thread)
    synthesis = await asyncio.to_thread(
        agent_synthesizer.synthesize, decision.primary_question, responses,
        api_key=api_key,
    )
    yield _sse("synthesis", {"synthesis": synthesis})

    # Eval — faithfulness (only with source) + contradictions always
    claim_evals = []
    if source_text_for_eval:
        claim_evals = await faithfulness.evaluate_panel_async(
            responses, source_text_for_eval, api_key=api_key,
        )
    contradictions = await asyncio.to_thread(
        faithfulness.find_contradictions, responses, api_key=api_key,
    )
    stats = calibration.calibrate(claim_evals, contradictions)
    yield _sse(
        "eval",
        {
            "stats": stats.to_dict(),
            "claim_evals": [e.to_dict() for e in claim_evals],
            "contradictions": [c.to_dict() for c in contradictions],
        },
    )

    yield _sse("complete", {})


async def stream_question(
    payload: PanelRequest,
) -> AsyncIterator[dict[str, str]]:
    decision = await asyncio.to_thread(
        agent_router.route, payload.query, api_key=payload.anthropic_api_key
    )
    selected = _filter_active(decision, payload.agents_active)
    async for evt in _stream_question_or_search_or_document(
        "question",
        decision,
        selected,
        contexts=None,
        mode_directive=question_mode.MODE_DIRECTIVE,
        source_text_for_eval=None,
        api_key=payload.anthropic_api_key,
    ):
        yield evt


async def stream_search(
    payload: PanelRequest,
) -> AsyncIterator[dict[str, str]]:
    perplexity_key = payload.perplexity_api_key or os.environ.get("PERPLEXITY_API_KEY")
    if not perplexity_key:
        raise HTTPException(
            400,
            "search mode requires a Perplexity API key — either set "
            "PERPLEXITY_API_KEY on the server or include perplexity_api_key in the request",
        )

    decision = await asyncio.to_thread(
        agent_router.route, payload.query, api_key=payload.anthropic_api_key
    )
    queries = (decision.search_queries or [decision.primary_question])[:3]

    raw_results = await asyncio.gather(
        *[asyncio.to_thread(search_mode._perplexity_query, q, api_key=perplexity_key)
          for q in queries]
    )
    blocks = []
    for q, raw in zip(queries, raw_results):
        ans, citations = search_mode._extract(raw)
        blocks.append({"query": q, "answer": ans, "citations": citations})

    context = search_mode._build_context(blocks)

    selected = _filter_active(decision, payload.agents_active)
    contexts = {a: context for a in selected}

    yield _sse("search_results", {"blocks": blocks})

    async for evt in _stream_question_or_search_or_document(
        "search",
        decision,
        selected,
        contexts=contexts,
        mode_directive=search_mode.MODE_DIRECTIVE,
        source_text_for_eval=context,
        api_key=payload.anthropic_api_key,
    ):
        yield evt


async def stream_document(
    payload: PanelRequest,
) -> AsyncIterator[dict[str, str]]:
    if not payload.file_tokens:
        raise HTTPException(400, "document mode requires file_tokens")

    file_paths = [_path_for_token(t) for t in payload.file_tokens]

    if payload.anonymize:
        # SAFETY: anonymize before any API call. The original-to-pseudonym
        # mapping never leaves this process.
        raw_texts = await asyncio.to_thread(
            lambda: [document_mode._read_text(p) for p in file_paths]
        )
        redacted_texts, _per_doc_maps, combined_map = await asyncio.to_thread(
            anonymize_corpus, raw_texts
        )
        yield _sse(
            "anonymized",
            {
                "filenames": [os.path.basename(p) for p in file_paths],
                "persons_remapped": len(combined_map.persons),
                "orgs_remapped": len(combined_map.organizations),
                "preserved_count": len(combined_map.preserved),
            },
        )
        items = [
            (os.path.basename(p), redacted_texts[i])
            for i, p in enumerate(file_paths)
        ]
        store, per_file, combined_preview = await asyncio.to_thread(
            document_mode.index_text_corpus, items
        )
        eval_source = "\n\n".join(
            f"--- {os.path.basename(file_paths[i])} ---\n{redacted_texts[i]}"
            for i in range(len(file_paths))
        )
    else:
        # index_files reads, chunks, embeds N files into one ChromaDB store.
        store, per_file, combined_preview = await asyncio.to_thread(
            document_mode.index_files, file_paths
        )
        # For faithfulness eval: the agent should be checkable against the union
        # of all indexed documents. Read text again for eval source.
        full_texts: list[str] = []
        for path in file_paths:
            try:
                t = document_mode._read_text(path)
                if t.strip():
                    full_texts.append(f"--- {os.path.basename(path)} ---\n{t}")
            except Exception:
                pass
        eval_source = "\n\n".join(full_texts)

    total_chunks = sum(f["chunks"] for f in per_file)
    successful = [f for f in per_file if f["chunks"] > 0]

    if not successful:
        raise HTTPException(400, "no text extracted from any uploaded file")

    yield _sse(
        "documents_indexed",
        {
            "files": per_file,
            "total_chunks": total_chunks,
            "successful_count": len(successful),
        },
    )

    routing_input = document_mode._build_routing_input(
        combined_preview, payload.query or None
    )
    decision = await asyncio.to_thread(
        agent_router.route, routing_input, api_key=payload.anthropic_api_key
    )
    if payload.query:
        decision.primary_question = payload.query

    selected = _filter_active(decision, payload.agents_active)
    contexts: dict[str, str] = {}
    for a in selected:
        contexts[a] = retrieve_context(
            store, f"{a} perspective: {decision.primary_question}", k=10
        )

    async for evt in _stream_question_or_search_or_document(
        "document",
        decision,
        selected,
        contexts=contexts,
        mode_directive=document_mode.MODE_DIRECTIVE,
        source_text_for_eval=eval_source,
        api_key=payload.anthropic_api_key,
    ):
        yield evt


async def stream_interview(
    payload: PanelRequest,
) -> AsyncIterator[dict[str, str]]:
    if not payload.file_tokens:
        raise HTTPException(400, "interview mode requires file_tokens")

    paths = [_path_for_token(t) for t in payload.file_tokens]
    raw_docs = [interview_mode._read_interview(p) for p in paths]

    if payload.anonymize:
        redacted_docs, per_doc_maps, combined_map = anonymize_corpus(raw_docs)
    else:
        redacted_docs = raw_docs
        from core.anonymizer import AnonymizationMap
        per_doc_maps = [AnonymizationMap() for _ in raw_docs]
        combined_map = AnonymizationMap()

    expert_ids: list[str] = []
    for m in per_doc_maps:
        labels = sorted({lbl for lbl in m.persons.values()})
        expert_ids.append(labels[0] if labels else f"Expert_unknown_{len(expert_ids)}")

    yield _sse(
        "anonymized",
        {
            "filenames": [os.path.basename(p) for p in paths],
            "expert_ids": expert_ids,
            "persons_remapped": len(combined_map.persons),
            "orgs_remapped": len(combined_map.organizations),
            "preserved_count": len(combined_map.preserved),
            # NB: the de-anonymization map itself is intentionally NOT emitted —
            # local-only per spec.
        },
    )

    categories = tuple(payload.categories) if payload.categories else interview_mode.DEFAULT_CATEGORIES

    transcripts = list(zip(expert_ids, redacted_docs))

    extracted_all = []
    sem = asyncio.Semaphore(3)

    async def _extract_one(expert_id: str, transcript: str) -> list:
        async with sem:
            return await asyncio.to_thread(
                interview_mode._extract_claims_one, expert_id, transcript, categories
            )

    extract_tasks = {
        asyncio.create_task(_extract_one(eid, t)): eid
        for eid, t in transcripts
    }
    while extract_tasks:
        done, _pending = await asyncio.wait(
            extract_tasks.keys(), return_when=asyncio.FIRST_COMPLETED
        )
        for task in done:
            eid = extract_tasks.pop(task)
            claims = task.result()
            extracted_all.extend(claims)
            yield _sse(
                "extracted",
                {
                    "expert_id": eid,
                    "claims": [c.to_dict() for c in claims],
                },
            )

    clusters = await asyncio.to_thread(
        interview_mode._aggregate, extracted_all, categories
    )
    yield _sse("clusters", {"clusters": [c.to_dict() for c in clusters]})

    redacted_corpus = "\n\n".join(redacted_docs)
    await interview_mode._faithfulness_pass_async(clusters, redacted_corpus)

    summary = await asyncio.to_thread(interview_mode._exec_summary, clusters)
    yield _sse(
        "synthesis",
        {
            "executive_summary": summary,
            "clusters": [c.to_dict() for c in clusters],
        },
    )

    levels: dict[str, int] = {}
    for c in clusters:
        levels[c.consensus_level] = levels.get(c.consensus_level, 0) + 1
    graded = [c for c in clusters if c.faithful is not None]
    rate = round(sum(1 for c in graded if c.faithful) / len(graded), 3) if graded else 0.0
    yield _sse(
        "eval",
        {
            "stats": {
                "total_clusters": len(clusters),
                "by_consensus_level": levels,
                "faithfulness_rate": rate,
                "categories": list(categories),
                "expert_ids": expert_ids,
            },
            "claim_evals": [],
            "contradictions": [],
        },
    )
    yield _sse("complete", {})


@app.post("/api/panel/stream")
async def panel_stream(payload: PanelRequest, request: Request):
    # Gate demo (no-BYOK) traffic. BYOK requests bypass — visitor pays.
    byok = bool(payload.anthropic_api_key)
    client_ip = _extract_client_ip(request)
    decision = limits.check_and_record(client_ip, byok=byok)
    if not decision.allowed:
        # Don't even open the SSE stream; return a structured 429 the
        # frontend can decode and render the "demo limit reached" UI.
        raise HTTPException(
            status_code=429,
            detail={
                "type": "limit_reached",
                "reason": decision.reason,
                "ip_runs_today": decision.ip_runs_today,
                "ip_cap": decision.ip_cap,
                "global_runs_today": decision.global_runs_today,
                "global_cap": decision.global_cap,
                "message": _limit_message(decision.reason),
            },
        )

    async def event_generator():
        try:
            mode = payload.mode.lower()
            if mode == "question":
                async for evt in stream_question(payload):
                    yield evt
            elif mode == "search":
                async for evt in stream_search(payload):
                    yield evt
            elif mode == "document":
                async for evt in stream_document(payload):
                    yield evt
            elif mode == "interview":
                async for evt in stream_interview(payload):
                    yield evt
            else:
                yield _sse("error", {"message": f"unknown mode: {payload.mode}"})
        except HTTPException as e:
            yield _sse("error", {"message": str(e.detail), "status": e.status_code})
        except Exception as e:
            yield _sse("error", {"message": f"{type(e).__name__}: {e}"})

    return EventSourceResponse(event_generator())


def _limit_message(reason: str) -> str:
    if reason == "ip_cap":
        return (
            "You've reached the daily demo limit for this IP. Add your own "
            "Anthropic API key in settings to keep going, or come back tomorrow."
        )
    if reason == "global_cap":
        return (
            "Today's global demo budget is used up. Add your own Anthropic "
            "API key in settings to keep going, or come back tomorrow."
        )
    if reason == "demo_disabled":
        return (
            "Demo mode is currently disabled. Add your own Anthropic API "
            "key in settings to use the panel."
        )
    return "Limit reached."


# ----------------------------------------------------------------------
# Static frontend serving (production single-service deployment)
# ----------------------------------------------------------------------
# In dev: Vite serves the React app on :5173 and proxies /api/* to this
# server on :8000. We don't want to interfere with that — only mount
# static serving when the production build artifacts exist.
#
# In prod (Cloud Run): the multi-stage Dockerfile builds the React app
# and copies its output to web/dist/. This block then serves index.html
# at the root and the static assets, with SPA-style fallback so client-
# side routing works.

WEB_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "dist")
WEB_ASSETS = os.path.join(WEB_DIST, "assets")

if os.path.isdir(WEB_DIST):
    if os.path.isdir(WEB_ASSETS):
        app.mount("/assets", StaticFiles(directory=WEB_ASSETS), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str) -> FileResponse:
        # API requests that didn't match a real route should 404, NOT return index.html.
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="Not Found")

        # If the request is for a real file under web/dist/ (favicon, robots.txt,
        # etc.), serve it directly.
        candidate = os.path.normpath(os.path.join(WEB_DIST, full_path))
        # Defense-in-depth: ensure the resolved path stays inside WEB_DIST.
        if candidate.startswith(WEB_DIST) and os.path.isfile(candidate):
            return FileResponse(candidate)

        # Otherwise fall back to index.html for the SPA.
        index = os.path.join(WEB_DIST, "index.html")
        if os.path.isfile(index):
            return FileResponse(index)
        raise HTTPException(
            status_code=500,
            detail="Frontend build not found at web/dist/index.html",
        )
