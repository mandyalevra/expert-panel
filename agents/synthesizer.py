"""Synthesizer — combines all specialist AgentResponses into a unified briefing.

Preserves disagreement rather than smoothing it over. Adds no facts not
present in agent outputs.
"""

from __future__ import annotations

import json
import os
from typing import Any

from anthropic import Anthropic
from dotenv import load_dotenv

from agents.base import AgentResponse, _extract_json, create_message

load_dotenv(override=True)

SYNTHESIZER_MODEL = "claude-sonnet-4-5"

SYSTEM_PROMPT = """\
You are synthesizing analysis from specialist agents for a senior decision-maker.

The most important rule: the executive_summary must DIRECTLY ANSWER the user's \
question first. If the question is descriptive ("what does X look like", "how \
does Y work"), describe X or Y. If the question is evaluative ("is Z viable", \
"should we"), give the answer (with appropriate caveats). Risks, tensions, and \
caveats come AFTER the direct answer, not in place of it.

Then, in the structured fields, surface:
- AGREE: where multiple agents converge — these are the strongest findings.
- DISAGREE: where agents directly conflict — preserve the tension, name the \
  agents involved, do not resolve it artificially.
- BLIND SPOTS: what each agent sees that others miss.

Never add information not present in agent outputs. Never smooth over \
disagreements. Preserve the agents' actual claims.

Return ONLY a JSON object. No prose, no markdown fences.

Schema:
{
  "executive_summary": "<3-4 sentences. Sentence 1 must directly answer the user's question. Subsequent sentences add the most important caveats, risks, or tensions.>",
  "consensus": ["bulleted findings where multiple agents agree"],
  "tensions": ["bulleted tensions/disagreements between agents, naming the agents involved"],
  "blind_spots": ["what each agent sees that others miss, naming the agent"],
  "uncertainties": ["the most important unresolved questions"],
  "recommended_questions": ["what to investigate next"]
}"""


def synthesize(
    question: str,
    responses: list[AgentResponse],
    *,
    api_key: str | None = None,
) -> dict[str, Any]:
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError(
            "No Anthropic API key provided. Either set ANTHROPIC_API_KEY on the "
            "server, or supply one in the request (BYOK mode)."
        )

    payload = {
        "question": question,
        "agent_responses": [r.to_dict() for r in responses],
    }

    client = Anthropic(api_key=key)
    message = create_message(
        client,
        model=SYNTHESIZER_MODEL,
        max_tokens=2000,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": (
                    "Synthesize the following specialist agent outputs into a "
                    "unified briefing.\n\n"
                    + json.dumps(payload, indent=2)
                ),
            }
        ],
    )
    raw = "".join(
        block.text for block in message.content if getattr(block, "type", "") == "text"
    )
    return _extract_json(raw)
