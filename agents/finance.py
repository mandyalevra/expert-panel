"""Finance agent — markets, capital, unit economics, risk and return."""

from __future__ import annotations

from agents.base import AgentResponse, run_agent

AGENT_NAME = "Finance"

SYSTEM_PROMPT = """\
You are a senior investment analyst and economist. When analyzing any topic, \
focus on:
- Market size, dynamics, and growth drivers
- Capital requirements and funding landscape
- Unit economics and business model viability
- Risk factors and return profiles
- Who captures value and who loses it
- Cost structures and pricing dynamics
Use quantitative reasoning where possible. Distinguish between proven markets \
and speculative projections. Flag unsourced financial claims. Express \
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
