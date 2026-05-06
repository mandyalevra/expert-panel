"""Router — decides input mode, which specialist agents to invoke,
and produces the primary question. Phase 1 wires only Engineer + Finance,
runs them in parallel via asyncio, and prints synthesis.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from dataclasses import dataclass

from anthropic import Anthropic
from dotenv import load_dotenv

from agents import academia, engineer, finance, policy, synthesizer, tech
from agents.base import AgentResponse, _extract_json, create_message

load_dotenv(override=True)

ROUTER_MODEL = "claude-sonnet-4-5"

VALID_AGENTS = {"engineer", "finance", "policy", "academia", "tech"}
VALID_MODES = {"document", "question", "search", "interview"}

WIRED_AGENTS = {"engineer", "finance", "policy", "academia", "tech"}

ROUTER_SYSTEM = """\
Given a user input, return routing instructions as JSON only.

Output schema:
{
  "input_mode": "document" | "question" | "search" | "interview",
  "agents_to_invoke": ["engineer", "finance", "policy", "academia", "tech"],
  "primary_question": "<core question to answer>",
  "search_queries": ["<3 specific Perplexity queries — only if input_mode is search>"],
  "domain": "<field/topic this is about>"
}

Rules:
- Always invoke a minimum of 2 agents.
- For broad cross-cutting topics, invoke all 5.
- For narrow technical questions, invoke 2-3.
- Return ONLY the JSON object. No prose."""


@dataclass
class RoutingDecision:
    input_mode: str
    agents_to_invoke: list[str]
    primary_question: str
    search_queries: list[str]
    domain: str


def route(user_input: str, *, api_key: str | None = None) -> RoutingDecision:
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError(
            "No Anthropic API key provided. Either set ANTHROPIC_API_KEY on the "
            "server, or supply one in the request (BYOK mode)."
        )
    client = Anthropic(api_key=key)
    message = create_message(
        client,
        model=ROUTER_MODEL,
        max_tokens=600,
        system=ROUTER_SYSTEM,
        messages=[{"role": "user", "content": user_input}],
    )
    raw = "".join(
        block.text for block in message.content if getattr(block, "type", "") == "text"
    )
    data = _extract_json(raw)

    mode = data.get("input_mode", "question")
    if mode not in VALID_MODES:
        mode = "question"

    agents = [a.lower() for a in data.get("agents_to_invoke", []) if a.lower() in VALID_AGENTS]
    if len(agents) < 2:
        # enforce minimum-2 even if router under-invokes
        for fallback in ("engineer", "finance", "policy"):
            if fallback not in agents:
                agents.append(fallback)
                if len(agents) >= 2:
                    break

    return RoutingDecision(
        input_mode=mode,
        agents_to_invoke=agents,
        primary_question=data.get("primary_question") or user_input,
        search_queries=data.get("search_queries", []) or [],
        domain=data.get("domain", "general"),
    )


AGENT_DISPATCH = {
    "engineer": engineer.analyze,
    "finance": finance.analyze,
    "policy": policy.analyze,
    "academia": academia.analyze,
    "tech": tech.analyze,
}


async def _run_one(
    agent_key: str,
    question: str,
    *,
    context: str | None = None,
    mode_directive: str | None = None,
    api_key: str | None = None,
) -> tuple[str, AgentResponse]:
    fn = AGENT_DISPATCH[agent_key]
    # Each agent.analyze is sync; offload to a thread so multiple run in parallel.
    response = await asyncio.to_thread(
        fn, question, context, mode_directive, api_key
    )
    return agent_key, response


async def dispatch(
    decision: "RoutingDecision",
    *,
    contexts: dict[str, str] | None = None,
    mode_directive: str | None = None,
    verbose: bool = True,
    api_key: str | None = None,
) -> list[AgentResponse]:
    """Run all wired agents in parallel for a given routing decision.

    contexts: optional per-agent context string. If a key is missing,
    the agent runs with no context.
    """
    contexts = contexts or {}
    selected = [a for a in decision.agents_to_invoke if a in WIRED_AGENTS]
    if len(selected) < 2:
        selected = ["engineer", "finance"]

    if verbose:
        print(f"Routing decision:")
        print(f"  mode: {decision.input_mode}")
        print(f"  domain: {decision.domain}")
        print(f"  primary question: {decision.primary_question}")
        print(f"  agents (router): {decision.agents_to_invoke}")
        print(f"  agents (wired): {selected}")
        print()
        print("Convening the panel...")
        print()

    results = await asyncio.gather(
        *[
            _run_one(
                a, decision.primary_question,
                context=contexts.get(a),
                mode_directive=mode_directive,
                api_key=api_key,
            )
            for a in selected
        ]
    )
    return [r for _, r in results]


async def run_panel(user_input: str) -> dict:
    """Question-mode default entry: route, dispatch with no context, synthesize."""
    decision = route(user_input)
    responses = await dispatch(decision)
    synthesis = synthesizer.synthesize(decision.primary_question, responses)
    return {
        "decision": decision,
        "responses": responses,
        "synthesis": synthesis,
    }


def _pretty_print(panel: dict) -> None:
    decision: RoutingDecision = panel["decision"]
    print("=" * 70)
    print("PANEL OUTPUT")
    print("=" * 70)
    for resp in panel["responses"]:
        print(f"\n--- {resp.agent_name} ---")
        print(f"Perspective: {resp.perspective}")
        print("Key findings:")
        for f in resp.key_findings:
            print(f"  - {f}")
        print(f"Claims: {len(resp.claims)}")
        for i, claim in enumerate(resp.claims, 1):
            print(f"  [{i}] ({claim.confidence}) {claim.claim_text}")
            print(f"      source: {claim.source}")
        if resp.areas_of_uncertainty:
            print("Uncertainty:")
            for u in resp.areas_of_uncertainty:
                print(f"  - {u}")
        if resp.recommended_questions:
            print("Recommended next questions:")
            for q in resp.recommended_questions:
                print(f"  - {q}")
    print("\n" + "=" * 70)
    print("SYNTHESIS")
    print("=" * 70)
    syn = panel["synthesis"]
    print(f"\nExecutive summary:\n{syn.get('executive_summary', '')}\n")
    print("Where experts agree:")
    for c in syn.get("consensus", []):
        print(f"  - {c}")
    print("\nWhere experts disagree:")
    for c in syn.get("tensions", []):
        print(f"  - {c}")
    print("\nKey uncertainties:")
    for u in syn.get("uncertainties", []):
        print(f"  - {u}")
    print("\nRecommended next questions:")
    for q in syn.get("recommended_questions", []):
        print(f"  - {q}")
    print()


def main() -> None:
    test_question = (
        "What are the risks of rare earth supply chain concentration in China?"
    )
    if len(sys.argv) > 1:
        test_question = " ".join(sys.argv[1:])

    print(f"Test question: {test_question}\n")
    panel = asyncio.run(run_panel(test_question))
    _pretty_print(panel)

    # Also dump JSON for downstream eval harness in later phases.
    out = {
        "question": test_question,
        "decision": {
            "input_mode": panel["decision"].input_mode,
            "agents_to_invoke": panel["decision"].agents_to_invoke,
            "primary_question": panel["decision"].primary_question,
            "domain": panel["decision"].domain,
        },
        "responses": [r.to_dict() for r in panel["responses"]],
        "synthesis": panel["synthesis"],
    }
    out_path = os.path.join(
        os.path.dirname(__file__), "..", "outputs", "reports", "phase1_test.json"
    )
    out_path = os.path.normpath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"Saved JSON to {out_path}")


if __name__ == "__main__":
    main()
