"""Tests for proofdeck.budgets — retry/yield/wall-clock halt gates + advisory tokens."""

from datetime import datetime, timedelta, timezone

from proofdeck.budgets import (
    OK,
    HALT,
    DEFAULT_BUDGETS,
    advisory_token_totals,
    check_budgets,
    record_retry,
    record_yield,
)
from proofdeck.state import FALLBACK_BUDGETS, new_state


def _state(**overrides):
    st = new_state("run-1", "proj_p", "pack")
    st.update(overrides)
    return st


def test_retry_budget_exhausts():
    state = _state()
    for _ in range(3):
        state, verdict, reason = record_retry(state, "mod")
        assert verdict is OK
        assert reason is None
    state, verdict, reason = record_retry(state, "mod")  # the 4th retry halts
    assert verdict is HALT
    assert reason
    assert "mod" in reason
    # reason names the per-module limit (default 3)
    assert str(DEFAULT_BUDGETS["max_retries_per_module"]) in reason


def test_yield_budget_exhausts():
    state = _state()
    for _ in range(3):
        state, verdict, reason = record_yield(state)
        assert verdict is OK
        assert reason is None
    state, verdict, reason = record_yield(state)  # the 4th yield halts
    assert verdict is HALT
    assert reason
    assert str(DEFAULT_BUDGETS["max_yields"]) in reason


def test_wall_clock_exhausts():
    old = (datetime.now(timezone.utc) - timedelta(hours=9)).isoformat()
    state = _state(created=old)
    verdict, reason = check_budgets(state)
    assert verdict is HALT
    assert reason


def test_metrics_absence_is_not_a_halt(tmp_path):
    state = _state()
    snapshot = dict(state)
    verdict, reason = check_budgets(state)
    assert verdict is OK
    assert reason is None
    # advisory read returns zeros, never halts, never raises
    totals = advisory_token_totals(tmp_path)
    assert totals == {"input_tokens": 0, "output_tokens": 0, "records": 0}
    # check_budgets must not mutate its input state
    assert state == snapshot
    # the counter increments must not mutate their input either
    pre_retry = dict(state)
    out, verdict, reason = record_retry(state, "mod")
    assert state == pre_retry
    pre_yield = dict(state)
    out, verdict, reason = record_yield(state)
    assert state == pre_yield


def test_defaults_match_state_fallback():
    assert DEFAULT_BUDGETS == FALLBACK_BUDGETS