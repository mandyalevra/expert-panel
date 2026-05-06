"""Calibration — aggregate stats over per-claim faithfulness evaluations.

Surfaces: overall rate, per-agent rate, calibration cross-tab between
self-stated confidence (high/medium/low) and actual faithfulness rate.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from evals.faithfulness import ClaimEval, Contradiction


@dataclass
class CalibrationStats:
    total_claims: int
    faithful_count: int
    overall_faithfulness_rate: float
    by_agent: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_stated_confidence: dict[str, dict[str, Any]] = field(default_factory=dict)
    flagged_claims: list[dict[str, Any]] = field(default_factory=list)
    contradiction_count_by_severity: dict[str, int] = field(default_factory=dict)
    total_contradictions: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_claims": self.total_claims,
            "faithful_count": self.faithful_count,
            "overall_faithfulness_rate": self.overall_faithfulness_rate,
            "by_agent": self.by_agent,
            "by_stated_confidence": self.by_stated_confidence,
            "flagged_claims": self.flagged_claims,
            "contradiction_count_by_severity": self.contradiction_count_by_severity,
            "total_contradictions": self.total_contradictions,
        }


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 3) if denominator else 0.0


def calibrate(
    claim_evals: list[ClaimEval],
    contradictions: list[Contradiction] | None = None,
) -> CalibrationStats:
    contradictions = contradictions or []
    total = len(claim_evals)
    faithful = sum(1 for ev in claim_evals if ev.result.faithful)

    # Per-agent breakdown
    agent_buckets: dict[str, list[ClaimEval]] = defaultdict(list)
    for ev in claim_evals:
        agent_buckets[ev.agent_name].append(ev)
    by_agent = {
        name: {
            "claims": len(bucket),
            "faithful": sum(1 for e in bucket if e.result.faithful),
            "rate": _rate(sum(1 for e in bucket if e.result.faithful), len(bucket)),
        }
        for name, bucket in agent_buckets.items()
    }

    # Calibration cross-tab: stated confidence vs actual faithfulness rate
    conf_buckets: dict[str, list[ClaimEval]] = defaultdict(list)
    for ev in claim_evals:
        conf_buckets[ev.stated_confidence or "unknown"].append(ev)
    by_conf = {
        bucket: {
            "claims": len(items),
            "faithful": sum(1 for e in items if e.result.faithful),
            "rate": _rate(sum(1 for e in items if e.result.faithful), len(items)),
        }
        for bucket, items in conf_buckets.items()
    }

    flagged = [
        {
            "agent": ev.agent_name,
            "claim": ev.claim_text,
            "stated_confidence": ev.stated_confidence,
            "source": ev.source,
            "reasoning": ev.result.reasoning,
            "judge_confidence": ev.result.confidence,
        }
        for ev in claim_evals
        if not ev.result.faithful
    ]

    severity_counts: dict[str, int] = defaultdict(int)
    for c in contradictions:
        severity_counts[c.severity] += 1

    return CalibrationStats(
        total_claims=total,
        faithful_count=faithful,
        overall_faithfulness_rate=_rate(faithful, total),
        by_agent=by_agent,
        by_stated_confidence=by_conf,
        flagged_claims=flagged,
        contradiction_count_by_severity=dict(severity_counts),
        total_contradictions=len(contradictions),
    )


def format_summary(stats: CalibrationStats) -> str:
    lines: list[str] = []
    lines.append(
        f"Overall faithfulness: {stats.faithful_count}/{stats.total_claims} "
        f"= {stats.overall_faithfulness_rate * 100:.1f}%"
    )
    lines.append("")
    lines.append("By agent:")
    for name, b in stats.by_agent.items():
        lines.append(
            f"  {name:42s}  {b['faithful']:>3}/{b['claims']:<3}  "
            f"({b['rate'] * 100:.0f}%)"
        )
    lines.append("")
    lines.append("Calibration (stated confidence → actual faithfulness rate):")
    for bucket in ("high", "medium", "low", "unknown"):
        if bucket not in stats.by_stated_confidence:
            continue
        b = stats.by_stated_confidence[bucket]
        lines.append(
            f"  {bucket:8s}  {b['faithful']:>3}/{b['claims']:<3}  "
            f"({b['rate'] * 100:.0f}%)"
        )
    lines.append("")
    lines.append(
        f"Contradictions: {stats.total_contradictions} total"
        + (
            f" ({', '.join(f'{k}={v}' for k, v in stats.contradiction_count_by_severity.items())})"
            if stats.contradiction_count_by_severity
            else ""
        )
    )
    return "\n".join(lines)
