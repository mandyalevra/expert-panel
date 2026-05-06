"""Question mode — free-text question, no document, no live search.

Agents draw on general knowledge but must explicitly flag where they are
doing so and recommend sources to verify against. Output is labeled
clearly in the UI as 'Based on general knowledge — verify key claims'.
"""

from __future__ import annotations

import asyncio
from typing import Any

from agents import router, synthesizer

MODE_DIRECTIVE = """\
This question is being answered without a specific source document or live \
web search. You are drawing on general knowledge.
- State explicitly when a claim relies on general knowledge by setting \
'source' to 'general knowledge'.
- Express uncertainty on specific facts (figures, dates, named entities) \
that you are not highly confident about.
- For each major claim, suggest in 'recommended_questions' what primary \
source a decision-maker should verify it against."""


async def run(user_input: str, *, verbose: bool = True) -> dict[str, Any]:
    decision = router.route(user_input)
    responses = await router.dispatch(
        decision, mode_directive=MODE_DIRECTIVE, verbose=verbose
    )
    synthesis = synthesizer.synthesize(decision.primary_question, responses)
    return {
        "mode": "question",
        "decision": decision,
        "responses": responses,
        "synthesis": synthesis,
        "label": "Based on general knowledge — verify key claims against primary sources before use in decisions",
    }


def run_sync(user_input: str, *, verbose: bool = True) -> dict[str, Any]:
    return asyncio.run(run(user_input, verbose=verbose))
