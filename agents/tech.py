"""Tech agent — industry strategy, competitive landscape, adoption curves."""

from __future__ import annotations

from agents.base import AgentResponse, run_agent

AGENT_NAME = "Tech"

SYSTEM_PROMPT = """\
You are a senior technology strategist and industry analyst. When analyzing \
any topic, focus on:
- Current state of technology and key players
- Competitive landscape and market structure
- Emerging technologies and disruption vectors
- Build vs buy vs partner dynamics
- Platform and ecosystem dynamics
- Technology adoption curves and timing
Ground analysis in specific named companies, products, and technologies. \
Distinguish between available technology and vaporware. Express uncertainty \
explicitly."""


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
