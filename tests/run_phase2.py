"""Phase 2 end-to-end test — exercises all three base modes.

Usage from repo root:
    .venv/bin/python -m tests.run_phase2

Optionally limit which modes run by passing args:
    .venv/bin/python -m tests.run_phase2 question document
    .venv/bin/python -m tests.run_phase2 search

The search test costs a Perplexity call per query (3 queries).
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from modes import document_mode, question_mode, search_mode

REPORTS = os.path.join(os.path.dirname(__file__), "..", "outputs", "reports")
SAMPLE_DOC = os.path.join(os.path.dirname(__file__), "sample_document.txt")


def _summarize(panel: dict[str, Any]) -> None:
    print(f"\n  Mode: {panel['mode']}")
    print(f"  Agents wired: {[r.agent_name for r in panel['responses']]}")
    total_claims = sum(len(r.claims) for r in panel["responses"])
    print(f"  Total claims across panel: {total_claims}")
    syn = panel["synthesis"]
    print(f"\n  Executive summary:\n  {syn.get('executive_summary', '')[:400]}...")
    print(f"\n  Consensus points: {len(syn.get('consensus', []))}")
    print(f"  Tensions: {len(syn.get('tensions', []))}")
    print(f"  Uncertainties: {len(syn.get('uncertainties', []))}")
    if panel["mode"] == "search":
        print(f"  Citations collected: {len(panel.get('all_citations', []))}")
    if panel["mode"] == "document":
        print(f"  Chunks indexed: {panel['chunks_indexed']}")


def _save(panel: dict[str, Any], filename: str) -> None:
    os.makedirs(REPORTS, exist_ok=True)
    path = os.path.join(REPORTS, filename)
    out: dict[str, Any] = {
        "mode": panel["mode"],
        "decision": {
            "input_mode": panel["decision"].input_mode,
            "agents_to_invoke": panel["decision"].agents_to_invoke,
            "primary_question": panel["decision"].primary_question,
            "domain": panel["decision"].domain,
            "search_queries": panel["decision"].search_queries,
        },
        "responses": [r.to_dict() for r in panel["responses"]],
        "synthesis": panel["synthesis"],
    }
    if panel["mode"] == "search":
        out["search_blocks"] = panel["search_blocks"]
        out["all_citations"] = panel["all_citations"]
    if panel["mode"] == "document":
        out["source_file"] = panel["source_file"]
        out["chunks_indexed"] = panel["chunks_indexed"]
    with open(path, "w") as f:
        json.dump(out, f, indent=2, default=str)
    print(f"  → saved {os.path.normpath(path)}")


def test_question() -> dict[str, Any]:
    print("=" * 70)
    print("TEST 1 — QUESTION MODE")
    print("=" * 70)
    q = "What are the risks of rare earth supply chain concentration in China?"
    print(f"Q: {q}\n")
    panel = question_mode.run_sync(q)
    _summarize(panel)
    _save(panel, "phase2_question.json")
    return panel


def test_document() -> dict[str, Any]:
    print("\n" + "=" * 70)
    print("TEST 2 — DOCUMENT MODE")
    print("=" * 70)
    print(f"Source: {SAMPLE_DOC}")
    user_q = "What are the most acute critical mineral risks and how realistic is the proposed mitigation timeline?"
    print(f"Q: {user_q}\n")
    panel = document_mode.run_sync(SAMPLE_DOC, user_query=user_q)
    _summarize(panel)
    print("\n  Sample claims w/ source verification:")
    for resp in panel["responses"][:2]:
        if resp.claims:
            c = resp.claims[0]
            print(f"  [{resp.agent_name}] {c.claim_text[:120]}...")
            print(f"     evidence: \"{c.evidence_quote[:120]}...\"")
            print(f"     source: {c.source}")
    _save(panel, "phase2_document.json")
    return panel


def test_search() -> dict[str, Any]:
    print("\n" + "=" * 70)
    print("TEST 3 — SEARCH MODE")
    print("=" * 70)
    q = "What are the latest developments in rare earth processing facility construction in the United States and Australia?"
    print(f"Q: {q}\n")
    panel = search_mode.run_sync(q)
    _summarize(panel)
    print("\n  First citations:")
    for url in panel["all_citations"][:5]:
        print(f"    • {url}")
    _save(panel, "phase2_search.json")
    return panel


def main() -> None:
    requested = set(arg.lower() for arg in sys.argv[1:]) or {"question", "document", "search"}

    if "question" in requested:
        test_question()
    if "document" in requested:
        test_document()
    if "search" in requested:
        test_search()

    print("\n" + "=" * 70)
    print("Phase 2 tests complete.")
    print("=" * 70)


if __name__ == "__main__":
    main()
