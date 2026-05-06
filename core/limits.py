"""Demo-mode rate limiter and global spend cap.

Used to bound the cost of public demo traffic when a request does NOT
bring its own Anthropic key. BYOK requests bypass these limits entirely.

Configuration (env vars, all optional):
    DEMO_RUNS_PER_IP_PER_DAY      default 3
    DEMO_RUNS_PER_DAY_TOTAL       default 10
    DEMO_DAILY_SPEND_CAP_USD      default 5.00 (informational; we count runs)
    DEMO_DISABLED                 if set to "1", server rejects all demo
                                  requests outright (BYOK still works)

Storage: in-memory dict, reset whenever the calendar UTC date changes.
This is fine for a single Cloud Run instance (min/max=1) — if you ever
horizontally scale, swap in Firestore here.
"""

from __future__ import annotations

import datetime
import os
import threading
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class _DailyCounters:
    date: str  # ISO date "2026-05-06"
    total_runs: int = 0
    by_ip: dict[str, int] = field(default_factory=dict)


_state = _DailyCounters(date="")
_lock = threading.Lock()


def _today_utc() -> str:
    return datetime.datetime.utcnow().strftime("%Y-%m-%d")


def _runs_per_ip_cap() -> int:
    return int(os.environ.get("DEMO_RUNS_PER_IP_PER_DAY", "3"))


def _runs_per_day_cap() -> int:
    return int(os.environ.get("DEMO_RUNS_PER_DAY_TOTAL", "10"))


def _disabled() -> bool:
    return os.environ.get("DEMO_DISABLED", "").strip() == "1"


@dataclass
class LimitDecision:
    allowed: bool
    reason: str = ""        # "ok" | "ip_cap" | "global_cap" | "demo_disabled"
    ip_runs_today: int = 0
    ip_cap: int = 0
    global_runs_today: int = 0
    global_cap: int = 0


def check_and_record(client_ip: str, *, byok: bool) -> LimitDecision:
    """Returns whether this run is allowed. If allowed, increments counters
    (i.e. this acts as both check and reservation; call once per panel run).

    BYOK requests are always allowed and do not increment any counter — the
    visitor is paying their own bill.
    """
    if byok:
        return LimitDecision(allowed=True, reason="byok")

    today = _today_utc()
    with _lock:
        global _state
        if _state.date != today:
            _state = _DailyCounters(date=today)

        if _disabled():
            return LimitDecision(
                allowed=False,
                reason="demo_disabled",
                ip_cap=_runs_per_ip_cap(),
                global_cap=_runs_per_day_cap(),
            )

        ip_runs = _state.by_ip.get(client_ip, 0)
        ip_cap = _runs_per_ip_cap()
        if ip_runs >= ip_cap:
            return LimitDecision(
                allowed=False,
                reason="ip_cap",
                ip_runs_today=ip_runs,
                ip_cap=ip_cap,
                global_runs_today=_state.total_runs,
                global_cap=_runs_per_day_cap(),
            )

        global_cap = _runs_per_day_cap()
        if _state.total_runs >= global_cap:
            return LimitDecision(
                allowed=False,
                reason="global_cap",
                ip_runs_today=ip_runs,
                ip_cap=ip_cap,
                global_runs_today=_state.total_runs,
                global_cap=global_cap,
            )

        _state.by_ip[client_ip] = ip_runs + 1
        _state.total_runs += 1
        return LimitDecision(
            allowed=True,
            reason="ok",
            ip_runs_today=ip_runs + 1,
            ip_cap=ip_cap,
            global_runs_today=_state.total_runs,
            global_cap=global_cap,
        )


def status() -> dict:
    """Read-only snapshot for /api/health and admin debugging."""
    today = _today_utc()
    with _lock:
        if _state.date != today:
            return {
                "date": today,
                "global_runs_today": 0,
                "global_cap": _runs_per_day_cap(),
                "ip_cap": _runs_per_ip_cap(),
                "demo_disabled": _disabled(),
            }
        return {
            "date": _state.date,
            "global_runs_today": _state.total_runs,
            "global_cap": _runs_per_day_cap(),
            "ip_cap": _runs_per_ip_cap(),
            "demo_disabled": _disabled(),
        }
