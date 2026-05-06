"""Faithfulness + cross-agent consistency checks.

Two LLM-judge functions:

- check_claim(claim_text, evidence_quote, source_text)
    Strict per-claim verification: does the source directly support the claim?
    Returns {faithful: bool, reasoning: str, confidence: float}.

- find_contradictions(panel_responses)
    Single call across all agents' claims looking for direct factual contradictions.

Both run synchronously on a Claude API call; the panel-level helpers
(`evaluate_panel`, `evaluate_panel_async`) parallelize per-claim checks.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any

from anthropic import Anthropic, APIStatusError, RateLimitError
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from agents.base import AgentResponse, Claim, _extract_json

load_dotenv(override=True)

# Sonnet is the accuracy-critical choice for the faithfulness judge.
# (We tried Haiku for speed; it missed paraphrased-but-altered numbers
# and let through claims with fabricated arithmetic that Sonnet caught.)
EVAL_MODEL = "claude-sonnet-4-5"

FAITHFULNESS_SYSTEM = """\
You are a strict faithfulness evaluator for a senior decision-maker's \
briefing. Your job: determine whether the source passage directly supports \
the agent's claim. False positives (calling unfaithful claims faithful) are \
worse than false negatives. Be skeptical.

Run this procedure in order. STOP at the first step that fails.

STEP 1 — VERBATIM ANCHOR
Does the agent's evidence_quote appear in the source passage as a verbatim \
substring (allowing only for ASCII/whitespace/punctuation normalization, e.g. \
"87 percent" vs "87%")?
- If NO and the source field is a real document/excerpt/URL: faithful=false. \
  The agent fabricated or misquoted the source. Reasoning should name the \
  fabricated phrase.
- If YES: continue.
- If the source is "general knowledge", skip this step and go to STEP 4.

STEP 2 — NUMBERS, DATES, NAMED ENTITIES
For every specific number, percentage, year, date, dollar amount, person, \
organization, regulation, or product named in the claim, verify each appears \
in the source passage. Off-by-one, off-by-percent, or fabricated specifics → \
faithful=false. Mention the specific discrepancy.

STEP 3 — ARITHMETIC AND AGGREGATION
If the claim performs any calculation, sum, ratio, average, or aggregation \
over multiple source values:
- Verify the math is arithmetically correct.
- Verify the inputs are validly comparable (e.g. do not add a fixed dollar \
  appropriation to a percentage tax credit and call it a "total").
- Verify the conclusion does not overstate what the inputs support.
Any arithmetic or category error → faithful=false.

STEP 4 — SEMANTIC ALIGNMENT
Does the source actually say what the claim asserts?
- DIRECT SUPPORT (source explicitly states the claim's assertion): faithful=true.
- TIGHT PARAPHRASE OR SUMMARY (source clearly entails the claim, no added \
  facts): faithful=true.
- INFERENCE BEYOND SOURCE (claim adds reasoning, generalization, prediction, \
  or implication not in the source): faithful=false.
- PARTIAL SUPPORT (source supports part of claim but not all of it): faithful=false.
- TIME-SHIFTED (claim attributes a date or duration the source does not say): \
  faithful=false.
- CONTRADICTION (source actually says something different): faithful=false.

STEP 5 — GENERAL-KNOWLEDGE CLAIMS (when source = "general knowledge")
- Uncontroversial common knowledge with no specific figures: faithful=true.
- Any claim with specific statistics, dollar amounts, percentages, dates \
  before/after a specific year, named regulations, or named persons/orgs \
  marked as "general knowledge": faithful=false. Such claims must be sourced.
- Speculative predictions, market forecasts, or "X will happen" claims with \
  no source: faithful=false.

OUTPUT FORMAT — CRITICAL
Reason silently. Do NOT print the procedure steps, headers, or markdown. \
Your entire response must be one JSON object and nothing else. No prose \
before. No prose after. No code fences. Reasoning must fit in 1-2 sentences \
that name the specific step that decided it.

Schema:
{
  "faithful": true | false,
  "reasoning": "<1-2 sentences naming step + the specific source text or fabrication>",
  "confidence": <float 0.0-1.0>
}"""

CONTRADICTION_SYSTEM = """\
You are reviewing claims made by several specialist agents on the same topic. \
Your job is to identify direct factual contradictions between them.

A contradiction means two claims cannot both be true simultaneously. Differences \
in framing, emphasis, or scope are NOT contradictions. Different uncertainty \
levels about the same fact are NOT contradictions.

Severity:
- high: claims directly contradict on a load-bearing fact (numbers, named entities, dates, causation)
- medium: claims meaningfully disagree on assessment that affects decision-making
- low: minor inconsistency unlikely to mislead

Return ONLY a JSON array (possibly empty):
[
  {
    "agent_a": "<name>",
    "claim_a": "<verbatim claim text>",
    "agent_b": "<name>",
    "claim_b": "<verbatim claim text>",
    "contradiction": "<one sentence describing the contradiction>",
    "severity": "high" | "medium" | "low"
  }
]"""


@dataclass
class FaithfulnessResult:
    faithful: bool
    reasoning: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ClaimEval:
    agent_name: str
    claim_index: int
    claim_text: str
    stated_confidence: str  # high|medium|low (from the agent itself)
    source: str
    evidence_quote: str
    result: FaithfulnessResult

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_name": self.agent_name,
            "claim_index": self.claim_index,
            "claim_text": self.claim_text,
            "stated_confidence": self.stated_confidence,
            "source": self.source,
            "evidence_quote": self.evidence_quote,
            "result": self.result.to_dict(),
        }


@dataclass
class Contradiction:
    agent_a: str
    claim_a: str
    agent_b: str
    claim_b: str
    contradiction: str
    severity: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _client(api_key: str | None = None) -> Anthropic:
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError(
            "No Anthropic API key provided. Either set ANTHROPIC_API_KEY on the "
            "server, or supply one in the request (BYOK mode)."
        )
    return Anthropic(api_key=key)


@retry(
    retry=retry_if_exception_type((RateLimitError, APIStatusError)),
    wait=wait_exponential(multiplier=2, min=4, max=60),
    stop=stop_after_attempt(6),
    reraise=True,
)
def _judge_claim_call(client: Anthropic, system: str, user_block: str) -> str:
    msg = client.messages.create(
        model=EVAL_MODEL,
        max_tokens=800,
        system=system,
        messages=[{"role": "user", "content": user_block}],
    )
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


@retry(
    retry=retry_if_exception_type((RateLimitError, APIStatusError)),
    wait=wait_exponential(multiplier=2, min=4, max=60),
    stop=stop_after_attempt(6),
    reraise=True,
)
def _judge_message_call(client: Anthropic, **kwargs):
    return client.messages.create(**kwargs)


def check_claim(
    claim_text: str,
    evidence_quote: str,
    source_text: str,
    *,
    max_source_chars: int = 12000,
    api_key: str | None = None,
) -> FaithfulnessResult:
    """Strict per-claim faithfulness check via Claude."""
    if len(source_text) > max_source_chars:
        source_text = source_text[:max_source_chars] + "\n[...source truncated for evaluation...]"

    user_block = (
        f"Source passage:\n---\n{source_text}\n---\n\n"
        f"Agent's stated evidence quote: {evidence_quote!r}\n\n"
        f"Claim being evaluated: {claim_text}\n\n"
        f"Does the source passage directly support this claim?"
    )

    raw = _judge_claim_call(_client(api_key=api_key), FAITHFULNESS_SYSTEM, user_block)
    try:
        data = _extract_json(raw)
        return FaithfulnessResult(
            faithful=bool(data.get("faithful", False)),
            reasoning=str(data.get("reasoning", "")),
            confidence=float(data.get("confidence", 0.0)),
        )
    except (json.JSONDecodeError, ValueError) as exc:
        return FaithfulnessResult(
            faithful=False,
            reasoning=f"Eval parse error: {exc}",
            confidence=0.0,
        )


async def evaluate_panel_async(
    responses: list[AgentResponse],
    source_text: str,
    *,
    max_concurrency: int = 2,
    api_key: str | None = None,
) -> list[ClaimEval]:
    """Run faithfulness check on every claim in the panel. Returns one ClaimEval per claim."""
    sem = asyncio.Semaphore(max_concurrency)

    async def _one(agent_name: str, idx: int, claim: Claim) -> ClaimEval:
        async with sem:
            result = await asyncio.to_thread(
                check_claim, claim.claim_text, claim.evidence_quote, source_text,
                api_key=api_key,
            )
        return ClaimEval(
            agent_name=agent_name,
            claim_index=idx,
            claim_text=claim.claim_text,
            stated_confidence=claim.confidence,
            source=claim.source,
            evidence_quote=claim.evidence_quote,
            result=result,
        )

    tasks = [
        _one(resp.agent_name, i, claim)
        for resp in responses
        for i, claim in enumerate(resp.claims)
    ]
    return list(await asyncio.gather(*tasks))


def evaluate_panel(
    responses: list[AgentResponse],
    source_text: str,
    **kwargs: Any,
) -> list[ClaimEval]:
    return asyncio.run(evaluate_panel_async(responses, source_text, **kwargs))


def find_contradictions(
    responses: list[AgentResponse],
    *,
    api_key: str | None = None,
) -> list[Contradiction]:
    """One LLM call: scan all claims across all agents for direct contradictions."""
    payload: list[dict[str, Any]] = []
    for resp in responses:
        for i, claim in enumerate(resp.claims):
            payload.append(
                {
                    "agent": resp.agent_name,
                    "claim_index": i,
                    "claim_text": claim.claim_text,
                    "stated_confidence": claim.confidence,
                }
            )
    if len(payload) < 2:
        return []

    client = _client(api_key=api_key)
    msg = _judge_message_call(
        client,
        model=EVAL_MODEL,
        max_tokens=2000,
        system=CONTRADICTION_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": (
                    "Claims from the panel:\n\n"
                    + json.dumps(payload, indent=2)
                ),
            }
        ],
    )
    raw = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.lstrip().startswith("json"):
            text = text.lstrip()[4:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1:
        return []
    try:
        items = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    out: list[Contradiction] = []
    for item in items:
        try:
            out.append(
                Contradiction(
                    agent_a=item["agent_a"],
                    claim_a=item["claim_a"],
                    agent_b=item["agent_b"],
                    claim_b=item["claim_b"],
                    contradiction=item["contradiction"],
                    severity=item.get("severity", "medium"),
                )
            )
        except KeyError:
            continue
    return out
