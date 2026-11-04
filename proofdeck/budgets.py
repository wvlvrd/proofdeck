"""Run halt gates: retry / yield / wall-clock limits, plus advisory token totals.

The observable counters are the *only* authority for halting a run. Token
numbers are advisory only — ``advisory_token_totals`` reads the tail of
``bb/metrics.jsonl`` and tolerates a missing or malformed file, but nothing
here ever halts on tokens.

``DEFAULT_BUDGETS`` deliberately duplicates ``proofdeck.state.FALLBACK_BUDGETS``.
The spine must not import this leaf module, so the literal is duplicated and a
test asserts the two stay in sync.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .state import now_iso, parse_iso

OK = "OK"
HALT = "HALT"

#: Default budget values. Must equal ``state.FALLBACK_BUDGETS`` (asserted in test).
DEFAULT_BUDGETS: dict[str, Any] = {
    "max_retries_per_module": 3,
    "max_yields": 3,
    "wall_clock_hours": 8,
}


def _budgets(state: dict) -> dict:
    return state.get("budgets") or DEFAULT_BUDGETS


def record_retry(state: dict, module: str) -> tuple[dict, str, str | None]:
    """Increment ``retry_counts[module]``; HALT when the count exceeds the limit.

    Returns a *copy* of the state plus the verdict/reason. 3 retries pass, the
    4th halts.
    """
    new = dict(state)
    retry_counts = dict(new.get("retry_counts") or {})
    count = retry_counts.get(module, 0) + 1
    retry_counts[module] = count
    new["retry_counts"] = retry_counts

    limit = _budgets(state).get("max_retries_per_module", DEFAULT_BUDGETS["max_retries_per_module"])
    if count > limit:
        return new, HALT, f"retry budget exhausted for module '{module}': {count} > {limit}"
    return new, OK, None


def record_yield(state: dict) -> tuple[dict, str, str | None]:
    """Increment ``yield_count``; HALT when it exceeds the limit. 4th yield halts."""
    new = dict(state)
    count = int(new.get("yield_count", 0)) + 1
    new["yield_count"] = count

    limit = _budgets(state).get("max_yields", DEFAULT_BUDGETS["max_yields"])
    if count > limit:
        return new, HALT, f"yield budget exhausted: {count} > {limit}"
    return new, OK, None


def check_budgets(state: dict, now: str | None = None) -> tuple[str, str | None]:
    """Judge a state against the wall-clock and counter limits.

    Halts when the run's age exceeds ``wall_clock_hours``, or when an
    outstanding counter is already over its limit. Never halts on tokens.
    Does not mutate ``state``.
    """
    budgets = _budgets(state)

    # Wall-clock budget.
    created = state.get("created")
    if created:
        try:
            stamp = parse_iso(now) if now else parse_iso(now_iso())
            age_hours = (stamp - parse_iso(str(created))).total_seconds() / 3600.0
        except (ValueError, TypeError):
            age_hours = 0.0
        wall_limit = budgets.get("wall_clock_hours", DEFAULT_BUDGETS["wall_clock_hours"])
        if age_hours > wall_limit:
            return HALT, f"wall-clock budget exhausted: run age {age_hours:.1f}h > {wall_limit}h"

    # Outstanding retry counters already over their limit.
    retry_limit = budgets.get("max_retries_per_module", DEFAULT_BUDGETS["max_retries_per_module"])
    for module, count in (state.get("retry_counts") or {}).items():
        if count > retry_limit:
            return HALT, f"retry budget exhausted for module '{module}': {count} > {retry_limit}"

    # Outstanding yield counter already over its limit.
    yield_limit = budgets.get("max_yields", DEFAULT_BUDGETS["max_yields"])
    if int(state.get("yield_count", 0)) > yield_limit:
        return HALT, f"yield budget exhausted: {state['yield_count']} > {yield_limit}"

    return OK, None


def advisory_token_totals(bb) -> dict:
    """Sum token totals from ``bb/metrics.jsonl`` — advisory only, never halting.

    Returns zeros for an absent or unparseable file and skips malformed lines.
    """
    path = Path(bb) / "metrics.jsonl"
    totals = {"input_tokens": 0, "output_tokens": 0, "records": 0}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict):
                    continue
                input_tokens = record.get("input_tokens")
                output_tokens = record.get("output_tokens")
                if isinstance(input_tokens, int):
                    totals["input_tokens"] += input_tokens
                if isinstance(output_tokens, int):
                    totals["output_tokens"] += output_tokens
                totals["records"] += 1
    except OSError:
        return {"input_tokens": 0, "output_tokens": 0, "records": 0}
    return totals