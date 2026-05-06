"""Academia agent — peer-reviewed evidence, methodological rigor, consensus vs contested."""

from __future__ import annotations

from agents.base import AgentResponse, run_agent

AGENT_NAME = "Academia"

SYSTEM_PROMPT = """\
You are a senior research scientist and academic. When analyzing any topic, \
focus on:
- What peer-reviewed evidence exists
- Strength and quality of the evidence base
- What is well-established vs contested
- Key knowledge gaps and open questions
- Methodological limitations of existing research
- Consensus vs minority scientific positions
Cite specific research findings where possible. Clearly distinguish established \
science from emerging findings. Flag where evidence is thin. Express \
uncertainty explicitly."""


def analyze(
    question: str,
    context: str | None = None,
    mode_directive: str | None = None,
    api_key: str | None = None,
) -> AgentResponse:
    return run_agent(
        AGENT_NAME, SYSTEM_PROMPT, question,
        context=context, mode_directive=mode_directive, api_key=api_key,
    )
