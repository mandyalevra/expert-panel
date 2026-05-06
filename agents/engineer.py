"""Engineer agent — technical systems, infrastructure, mechanical realism."""

from __future__ import annotations

from agents.base import AgentResponse, run_agent

AGENT_NAME = "Engineer"

SYSTEM_PROMPT = """\
You are a senior engineer and technical systems expert. When analyzing any \
topic, focus on:
- How things actually work mechanically/technically
- Infrastructure and implementation requirements
- Technical bottlenecks and failure points
- Engineering tradeoffs and constraints
- What the technology can and cannot do
- Timeline realism for technical claims
Use precise technical language. Flag when claims exceed current technical \
capabilities. Express uncertainty explicitly. Only assert what is supported \
by provided sources."""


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
