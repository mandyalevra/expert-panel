"""Phase 3 test — run the eval harness on saved Phase 2 outputs.

Document mode: faithfulness vs. the source document text.
Search mode:   faithfulness vs. aggregated Perplexity answers + citations.
Question mode: faithfulness skipped (no source); contradictions only.

All three modes also run the cross-agent contradiction check.

Usage:
    .venv/bin/python -m tests.run_phase3                # all three
    .venv/bin/python -m tests.run_phase3 document       # one mode
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from agents.base import AgentResponse, Claim
from evals import calibration, faithfulness

REPORTS = os.path.join(os.path.dirname(__file__), "..", "outputs", "reports")
SAMPLE_DOC = os.path.join(os.path.dirname(__file__), "sample_document.txt")


def _load_panel(filename: str) -> dict[str, Any]:
    with open(os.path.join(REPORTS, filename)) as f:
        return json.load(f)


def _hydrate_responses(panel: dict[str, Any]) -> list[AgentResponse]:
    out: list[AgentResponse] = []
    for r in panel["responses"]:
        out.append(
            AgentResponse(
                agent_name=r["agent_name"],
                perspective=r.get("perspective", ""),
                key_findings=r.get("key_findings", []),
                claims=[
                    Claim(
                        claim_text=c["claim_text"],
                        evidence_quote=c.get("evidence_quote", ""),
                        source=c.get("source", "general knowledge"),
                        confidence=c.get("confidence", "low"),
                        faithful=c.get("faithful"),
                    )
                    for c in r.get("claims", [])
                ],
                areas_of_uncertainty=r.get("areas_of_uncertainty", []),
                recommended_questions=r.get("recommended_questions", []),
            )
        )
    return out


def _search_source_text(panel: dict[str, Any]) -> str:
    blocks = panel.get("search_blocks", [])
    parts: list[str] = []
    for b in blocks:
        parts.append(f"Search query: {b.get('query', '')}")
        parts.append(b.get("answer", ""))
        for c in b.get("citations", []):
            parts.append(f"Citation: {c}")
        parts.append("---")
    return "\n".join(parts)


def _print_flagged(stats_dict: dict[str, Any], limit: int = 5) -> None:
    flagged = stats_dict.get("flagged_claims", [])
    if not flagged:
        print("\n  No unfaithful claims flagged.")
        return
    print(f"\n  Flagged claims ({len(flagged)} total, showing first {min(limit, len(flagged))}):")
    for fc in flagged[:limit]:
        print(f"    [{fc['agent']}] (stated: {fc['stated_confidence']}) {fc['claim'][:130]}")
        print(f"      source field: {fc['source']}")
        print(f"      judge: {fc['reasoning']}")


def _print_contradictions(contradictions: list[faithfulness.Contradiction]) -> None:
    if not contradictions:
        print("\n  No contradictions detected.")
        return
    print(f"\n  Contradictions ({len(contradictions)}):")
    for c in contradictions:
        print(f"    [{c.severity}] {c.agent_a} vs {c.agent_b} — {c.contradiction}")
        print(f"      A: {c.claim_a[:120]}")
        print(f"      B: {c.claim_b[:120]}")


def eval_document() -> None:
    print("=" * 70)
    print("EVAL — DOCUMENT MODE")
    print("=" * 70)
    panel = _load_panel("phase2_document.json")
    responses = _hydrate_responses(panel)
    with open(SAMPLE_DOC) as f:
        source_text = f.read()
    print(f"Loaded {sum(len(r.claims) for r in responses)} claims, "
          f"{len(source_text)} chars of source.\n")

    print("Running per-claim faithfulness checks (parallel)...")
    claim_evals = faithfulness.evaluate_panel(responses, source_text)

    print("Running cross-agent contradiction check...")
    contradictions = faithfulness.find_contradictions(responses)

    stats = calibration.calibrate(claim_evals, contradictions)
    print()
    print(calibration.format_summary(stats))
    _print_flagged(stats.to_dict())
    _print_contradictions(contradictions)

    out_path = os.path.join(REPORTS, "phase3_document_eval.json")
    with open(out_path, "w") as f:
        json.dump(
            {
                "stats": stats.to_dict(),
                "claim_evals": [e.to_dict() for e in claim_evals],
                "contradictions": [c.to_dict() for c in contradictions],
            },
            f,
            indent=2,
        )
    print(f"\n  → saved {os.path.normpath(out_path)}")


def eval_search() -> None:
    print("\n" + "=" * 70)
    print("EVAL — SEARCH MODE")
    print("=" * 70)
    panel = _load_panel("phase2_search.json")
    responses = _hydrate_responses(panel)
    source_text = _search_source_text(panel)
    print(f"Loaded {sum(len(r.claims) for r in responses)} claims, "
          f"{len(source_text)} chars of search-result text.\n")

    print("Running per-claim faithfulness checks (parallel)...")
    claim_evals = faithfulness.evaluate_panel(responses, source_text)

    print("Running cross-agent contradiction check...")
    contradictions = faithfulness.find_contradictions(responses)

    stats = calibration.calibrate(claim_evals, contradictions)
    print()
    print(calibration.format_summary(stats))
    _print_flagged(stats.to_dict())
    _print_contradictions(contradictions)

    out_path = os.path.join(REPORTS, "phase3_search_eval.json")
    with open(out_path, "w") as f:
        json.dump(
            {
                "stats": stats.to_dict(),
                "claim_evals": [e.to_dict() for e in claim_evals],
                "contradictions": [c.to_dict() for c in contradictions],
            },
            f,
            indent=2,
        )
    print(f"\n  → saved {os.path.normpath(out_path)}")


def eval_question() -> None:
    print("\n" + "=" * 70)
    print("EVAL — QUESTION MODE  (contradictions only — no source for faithfulness)")
    print("=" * 70)
    panel = _load_panel("phase2_question.json")
    responses = _hydrate_responses(panel)
    print(f"Loaded {sum(len(r.claims) for r in responses)} claims.\n")

    print("Running cross-agent contradiction check...")
    contradictions = faithfulness.find_contradictions(responses)

    stats = calibration.calibrate([], contradictions)
    print()
    print(calibration.format_summary(stats))
    _print_contradictions(contradictions)

    out_path = os.path.join(REPORTS, "phase3_question_eval.json")
    with open(out_path, "w") as f:
        json.dump(
            {
                "stats": stats.to_dict(),
                "contradictions": [c.to_dict() for c in contradictions],
            },
            f,
            indent=2,
        )
    print(f"\n  → saved {os.path.normpath(out_path)}")


def main() -> None:
    requested = set(arg.lower() for arg in sys.argv[1:]) or {"document", "search", "question"}
    if "document" in requested:
        eval_document()
    if "search" in requested:
        eval_search()
    if "question" in requested:
        eval_question()
    print("\n" + "=" * 70)
    print("Phase 3 eval complete.")
    print("=" * 70)


if __name__ == "__main__":
    main()
