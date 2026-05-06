"""Shared scaffolding for specialist agents.

Every specialist agent is a Claude API call with a unique system prompt.
They all return the same AgentResponse JSON shape so the synthesizer
and eval harness can treat them uniformly.
"""

from __future__ import annotations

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

load_dotenv(override=True)


@retry(
    retry=retry_if_exception_type((RateLimitError, APIStatusError)),
    wait=wait_exponential(multiplier=2, min=4, max=60),
    stop=stop_after_attempt(6),
    reraise=True,
)
def create_message(client: Anthropic, **kwargs):
    """Wrapper around client.messages.create with exponential backoff on
    RateLimitError / APIStatusError. Used by agents, router, synthesizer
    so a transient 429 never bubbles up as a panel-level failure."""
    return client.messages.create(**kwargs)

MODEL = "claude-sonnet-4-5"

UNIVERSAL_RULES = """\
Express uncertainty explicitly. Never assert facts you cannot support from \
provided sources or established knowledge. Use phrases like 'evidence suggests', \
'it is unclear whether', 'sources indicate' appropriately."""

OUTPUT_CONTRACT = """\
Return ONLY a single JSON object. No prose, no markdown fences, no commentary.

Schema:
{
  "agent_name": "<your agent name>",
  "perspective": "<1-2 sentence framing of how you see the question>",
  "key_findings": ["3-5 bullet point findings"],
  "claims": [
    {
      "claim_text": "<the claim>",
      "evidence_quote": "<direct quote from source, or 'general knowledge' if no source>",
      "source": "<source identifier, URL, or 'general knowledge'>",
      "confidence": "high" | "medium" | "low",
      "faithful": null
    }
  ],
  "areas_of_uncertainty": ["explicit unknowns or contested points"],
  "recommended_questions": ["what to explore next"]
}"""


@dataclass
class Claim:
    claim_text: str
    evidence_quote: str
    source: str
    confidence: str
    faithful: bool | None = None


@dataclass
class AgentResponse:
    agent_name: str
    perspective: str
    key_findings: list[str] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    areas_of_uncertainty: list[str] = field(default_factory=list)
    recommended_questions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: str, fallback_name: str) -> "AgentResponse":
        data = _extract_json(raw)
        claims = [
            Claim(
                claim_text=c.get("claim_text", ""),
                evidence_quote=c.get("evidence_quote", ""),
                source=c.get("source", "general knowledge"),
                confidence=c.get("confidence", "low"),
                faithful=c.get("faithful"),
            )
            for c in data.get("claims", [])
        ]
        return cls(
            agent_name=data.get("agent_name") or fallback_name,
            perspective=data.get("perspective", ""),
            key_findings=data.get("key_findings", []),
            claims=claims,
            areas_of_uncertainty=data.get("areas_of_uncertainty", []),
            recommended_questions=data.get("recommended_questions", []),
        )


def _extract_json(raw: str) -> dict[str, Any]:
    """Tolerate stray markdown fences or surrounding prose."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.lstrip().startswith("json"):
            text = text.lstrip()[4:]
        text = text.strip()
        if text.endswith("```"):
            text = text[:-3].strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object found in model output:\n{raw}")
    return json.loads(text[start : end + 1])


def _client(api_key: str | None = None) -> Anthropic:
    """Build an Anthropic client. Caller-supplied api_key (BYOK) wins;
    otherwise we fall back to the server's ANTHROPIC_API_KEY env var.
    """
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError(
            "No Anthropic API key provided. Either set ANTHROPIC_API_KEY on the "
            "server, or supply one in the request (BYOK mode)."
        )
    return Anthropic(api_key=key)


def _save_debug_output(agent_name: str, raw: str, stop_reason: str) -> None:
    """Persist a failed agent output for inspection. Called from the stub
    fallback path; safe to ignore failures here (we're already in a degraded
    state — don't make it worse)."""
    try:
        import datetime
        out_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "outputs",
            "agent_failures",
        )
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        safe_name = "".join(c if c.isalnum() else "_" for c in agent_name)[:40]
        path = os.path.join(out_dir, f"{ts}_{safe_name}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# stop_reason: {stop_reason}\n")
            f.write(f"# agent: {agent_name}\n")
            f.write(f"# saved: {ts}\n")
            f.write("# ---raw output below---\n\n")
            f.write(raw)
    except Exception:
        pass


def run_agent(
    agent_name: str,
    role_prompt: str,
    user_input: str,
    *,
    context: str | None = None,
    mode_directive: str | None = None,
    max_tokens: int = 4000,
    api_key: str | None = None,
) -> AgentResponse:
    """Run a single specialist agent and return a parsed AgentResponse.

    mode_directive: per-mode instruction injected into the system prompt
    (e.g. document mode's "use only the provided excerpts" rule).

    Resilience: if the model returns malformed or truncated JSON we retry
    once with an explicit "your previous response was invalid JSON" nudge.
    A second failure returns a stub AgentResponse so a single bad agent
    does not kill the whole panel.
    """
    parts = [role_prompt, UNIVERSAL_RULES]
    if mode_directive:
        parts.append(mode_directive)
    parts.append(OUTPUT_CONTRACT)
    system_prompt = "\n\n".join(parts)

    user_block = f"Question to analyze:\n{user_input}"
    if context:
        user_block = f"{user_block}\n\nProvided context:\n{context}"

    client = _client(api_key=api_key)
    messages: list[dict[str, Any]] = [{"role": "user", "content": user_block}]

    raw = ""
    stop_reason = ""
    for attempt in range(2):
        message = create_message(
            client,
            model=MODEL,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=messages,
        )
        raw = "".join(
            block.text for block in message.content
            if getattr(block, "type", "") == "text"
        )
        stop_reason = getattr(message, "stop_reason", "") or ""
        try:
            return AgentResponse.from_json(raw, fallback_name=agent_name)
        except (json.JSONDecodeError, ValueError):
            if attempt == 0:
                # Distinguish truncation (hit max_tokens) from malformed JSON.
                # The corrective nudge is different in each case.
                if stop_reason == "max_tokens":
                    nudge = (
                        "Your previous response was TRUNCATED — it hit the "
                        "output token limit before completing the JSON. Return "
                        "a SHORTER complete JSON object: at most 3 claims, each "
                        "with an evidence_quote of 25 words or fewer. 3 key "
                        "findings, not 5. Be terse. Return ONLY the JSON object."
                    )
                else:
                    nudge = (
                        "Your previous response was not valid JSON. Return ONLY "
                        "the complete JSON object, with all strings closed and "
                        "any internal quotes escaped as \\\". No prose, no "
                        "markdown fences."
                    )
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": nudge},
                ]
                continue
            # Final fallback: persist the raw output for debugging, then
            # return a stub so the panel still synthesizes.
            _save_debug_output(agent_name, raw, stop_reason)
            return AgentResponse(
                agent_name=agent_name,
                perspective=(
                    f"[{agent_name} response could not be parsed as JSON after retry "
                    f"(stop_reason={stop_reason}). Raw output saved to "
                    f"outputs/agent_failures/ for debugging.]"
                ),
                key_findings=[],
                claims=[],
                areas_of_uncertainty=[
                    "Agent output was malformed — analysis missing for this perspective."
                ],
                recommended_questions=[],
            )
    raise RuntimeError("unreachable")
