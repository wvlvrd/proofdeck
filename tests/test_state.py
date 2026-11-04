"""Tests for the run-lifecycle spine — ``proofdeck.state``.

Coverage required by the plan:
  * shipped templates + new_state validate against their JSON schemas
  * acceptance 'oneOf' rejects a check carrying BOTH literal and evaluator forms
  * save_state writes atomically (tmp + os.replace), never truncating state.json
  * acquire_lock is exclusive; the losing attempt modifies nothing
  * a stale lock (dead pid OR old heartbeat) is reclaimed; a fresh one is not
"""

import json
from pathlib import Path

import pytest
import yaml
from jsonschema import validate

from proofdeck import state

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = REPO_ROOT / "schemas"
TEMPLATES = REPO_ROOT / "templates"


def _schema(name):
    with open(SCHEMAS / name, encoding="utf-8") as fh:
        return json.load(fh)


def _template(name):
    with open(TEMPLATES / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# --------------------------------------------------------------------------- schemas


def test_schemas_load():
    # Template claims: C1(ASSUMED) has no evidence, C2(RUN) has evidence -> PASS.
    validate(_template("claim_ledger.yaml"), _schema("claim_ledger.schema.json"))

    validate(_template("acceptance.yaml"), _schema("acceptance.schema.json"))
    validate(_template("harness.yaml"), _schema("harness.schema.json"))
    validate(state.new_state("r1", "p", "_demo"), _schema("run_state.schema.json"))


def test_acceptance_rejects_both_forms():
    schema = _schema("acceptance.schema.json")
    sha = "0" * 64

    # Each single form alone PASSES.
    literal = {
        "id": "lit",
        "inputs": {"fixture": "fixtures/f.txt"},
        "cmd": ["python", "specs/solve.py"],
        "expect": {"exit_code": 0, "stdout_contains": "ok"},
    }
    validate({"checks": [literal]}, schema)

    evaluator = {
        "id": "ev",
        "inputs": {"artifact": "logs/out.csv"},
        "evaluator_script": "check_csv.py",
        "evaluator_sha256": sha,
    }
    validate({"checks": [evaluator]}, schema)

    # A check carrying BOTH forms at once fails validation.
    both = dict(literal)
    both["evaluator_script"] = "check_csv.py"
    both["evaluator_sha256"] = sha
    with pytest.raises(Exception):
        validate({"checks": [both]}, schema)


# --------------------------------------------------------------------------- atomicity


def test_writes_are_atomic(monkeypatch, tmp_path):
    bb = tmp_path / "r1"
    bb.mkdir()
    original = state.new_state("r1", "p", "_demo")
    state_path = state.state_path(bb)
    state_path.write_text(json.dumps(original), encoding="utf-8")
    original_on_disk = state_path.read_bytes()

    def boom(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(state.os, "replace", boom)

    with pytest.raises(OSError):
        state.save_state(bb, {"run_id": "r1", "project": "p", "pack": "_demo"})

    # os.replace never ran, so state.json is byte-identical to before...
    assert state_path.read_bytes() == original_on_disk
    # ...and there is no truncated/partial file at state.json (only the .tmp left).
    assert json.loads(state_path.read_text(encoding="utf-8")) == original


# --------------------------------------------------------------------------- locking


def _listing(bb):
    return {
        (str(p.relative_to(bb)), p.stat().st_size, p.stat().st_mtime_ns)
        for p in bb.rglob("*")
    }


def _write_lock(bb, payload):
    bb.mkdir(parents=True, exist_ok=True)
    (bb / ".lock").write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")


def test_lock_is_exclusive(tmp_path):
    bb = tmp_path / "r1"
    first = state.acquire_lock(bb)
    assert first["pid"] == state.os.getpid()

    before = _listing(bb)
    with pytest.raises(state.RunLocked):
        state.acquire_lock(bb)
    # The losing attempt must not modify the run directory (incl. the .lock).
    assert _listing(bb) == before


def test_stale_lock_recovered(tmp_path):
    bb = tmp_path / "r1"

    # Dead pid -> reclaimed.
    _write_lock(bb, {"pid": 999999, "created": state.now_iso(),
                     "heartbeat": state.now_iso()})
    acquired = state.acquire_lock(bb)
    assert acquired["pid"] == state.os.getpid()

    # Old heartbeat on a live pid -> reclaimed when stale_after_minutes=0.
    bb2 = tmp_path / "r2"
    state.acquire_lock(bb2)
    state.release_lock(bb2)
    _write_lock(bb2, {"pid": state.os.getpid(),
                      "created": "2000-01-01T00:00:00Z",
                      "heartbeat": "2000-01-01T00:00:00Z"})
    acquired2 = state.acquire_lock(bb2, stale_after_minutes=0)
    assert acquired2["pid"] == state.os.getpid()

    # A fresh lock from a live pid is NOT reclaimed. Heartbeat is second-precision,
    # so use a 1-minute threshold to stay clear of a second-boundary race.
    bb3 = tmp_path / "r3"
    state.acquire_lock(bb3)
    with pytest.raises(state.RunLocked):
        state.acquire_lock(bb3, stale_after_minutes=1)