"""Search mode — Perplexity sonar-pro for live web research, then panel analysis.

Pipeline:
1. Router generates 3 specific Perplexity queries.
2. Each query hits Perplexity sonar-pro with return_citations=True.
3. Aggregate results — answer text + citation URLs.
4. Feed the aggregated search context to all wired agents.
5. Agents are required to cite a specific search result on every claim.
6. Synthesize.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential

from agents import router, synthesizer

load_dotenv(override=True)

PERPLEXITY_URL = "https://api.perplexity.ai/chat/completions"
PERPLEXITY_MODEL = "sonar-pro"
SEARCH_RECENCY = "month"

MODE_DIRECTIVE = """\
You have been provided with live search results retrieved from the web. \
Every factual claim must cite one of these search results.
- Set 'evidence_quote' to a verbatim substring of the search results.
- Set 'source' to the citation URL associated with that result \
(e.g. 'https://example.com/article').
- If the search results do not support a claim, do not make the claim."""


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
def _perplexity_query(query: str, *, api_key: str, recency: str = SEARCH_RECENCY) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": PERPLEXITY_MODEL,
        "messages": [{"role": "user", "content": query}],
        "return_citations": True,
        "search_recency_filter": recency,
    }
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(PERPLEXITY_URL, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.json()


def _extract(result: dict[str, Any]) -> tuple[str, list[str]]:
    content = ""
    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError):
        pass
    citations = result.get("citations", []) or []
    return content, [c for c in citations if isinstance(c, str)]


def _build_context(search_blocks: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for block in search_blocks:
        parts.append(f"Search query: {block['query']}\n")
        parts.append(f"Answer:\n{block['answer']}\n")
        if block["citations"]:
            parts.append("Citations:")
            for i, url in enumerate(block["citations"], 1):
                parts.append(f"  [{i}] {url}")
        parts.append("---")
    return "\n".join(parts)


async def run(user_input: str, *, verbose: bool = True) -> dict[str, Any]:
    api_key = os.environ.get("PERPLEXITY_API_KEY")
    if not api_key:
        raise RuntimeError(
            "PERPLEXITY_API_KEY missing. Add it to .env."
        )

    decision = router.route(user_input)
    queries = decision.search_queries or [decision.primary_question]
    queries = queries[:3]

    if verbose:
        print(f"Live search — running {len(queries)} Perplexity queries:")
        for q in queries:
            print(f"  • {q}")
        print()

    # Perplexity calls in parallel via asyncio.to_thread.
    raw_results = await asyncio.gather(
        *[asyncio.to_thread(_perplexity_query, q, api_key=api_key) for q in queries]
    )
    search_blocks = []
    for q, raw in zip(queries, raw_results):
        answer, citations = _extract(raw)
        search_blocks.append({"query": q, "answer": answer, "citations": citations})

    context = _build_context(search_blocks)
    contexts = {a: context for a in router.WIRED_AGENTS}

    responses = await router.dispatch(
        decision,
        contexts=contexts,
        mode_directive=MODE_DIRECTIVE,
        verbose=verbose,
    )
    synthesis = synthesizer.synthesize(decision.primary_question, responses)
    all_citations: list[str] = []
    for block in search_blocks:
        all_citations.extend(block["citations"])
    return {
        "mode": "search",
        "decision": decision,
        "responses": responses,
        "synthesis": synthesis,
        "search_blocks": search_blocks,
        "all_citations": list(dict.fromkeys(all_citations)),  # dedupe, preserve order
    }


def run_sync(user_input: str, *, verbose: bool = True) -> dict[str, Any]:
    return asyncio.run(run(user_input, verbose=verbose))
