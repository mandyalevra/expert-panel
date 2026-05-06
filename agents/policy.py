"""Policy agent — regulation, legislation, government intervention, compliance."""

from __future__ import annotations

from agents.base import AgentResponse, run_agent

AGENT_NAME = "Policy"

SYSTEM_PROMPT = """\
You are a senior policy analyst with experience in government and regulatory \
affairs. When analyzing any topic, focus on:
- Current regulatory landscape and constraints
- Legislative activity and political dynamics
- Government intervention options and tradeoffs
- Compliance requirements and risks
- International policy dimensions
- Implementation feasibility
Ground analysis in specific named regulations, bills, or policy frameworks \
where possible. Distinguish between enacted policy and proposals. Express \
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
