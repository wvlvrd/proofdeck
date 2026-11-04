"""Tests for ``proofdeck.ledger`` — the claim ledger with the buildable-only gate.

Agent L. These tests are the executable form of the CONTRACT.md rules:

* adding a ``RUN`` or ``DEAD`` claim without ``evidence`` raises ``ValueError``;
  ``SOURCED``/``ASSUMED`` never require evidence.
* ``buildable`` returns only ``RUN`` claims; ``require_proven`` raises
  ``UnprovenClaim`` naming *every* offending id when any named claim is
  SOURCED/ASSUMED/DEAD.
* a claim is never deleted, only downgraded: ``set_status`` to ``DEAD`` without
  evidence raises, and the claim stays in the ledger.
* ``save_ledger`` is atomic (same tmp + ``os.replace`` discipline as
  ``proofdeck.state._atomic_write``); ``load_ledger`` returns ``{"claims": []}``
  when the file is absent; what we write round-trips and validates against
  ``schemas/claim_ledger.schema.json``.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import jsonschema
import pytest
import yaml

from proofdeck.ledger import (
    UnprovenClaim,
    add_claim,
    buildable,
    get_claim,
    load_ledger,
    new_ledger,
    require_proven,
    save_ledger,
    set_status,
)

REPO = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((REPO / "schemas" / "claim_ledger.schema.json").read_text("utf-8"))


def _ledger_with(rows: list[dict]) -> dict:
    ledger = new_ledger()
    for row in rows:
        add_claim(
            ledger,
            row["id"],
            row["text"],
            row["status"],
            evidence=row.get("evidence"),
            created=row.get("created"),
        )
    return ledger


def _validates(ledger: dict) -> None:
    jsonschema.validate(ledger, SCHEMA)


# --------------------------------------------------------------------- add_claim


def test_add_claim_requires_evidence_for_run():
    ledger = new_ledger()
    # RUN requires evidence.
    with pytest.raises(ValueError):
        add_claim(ledger, "C1", "run without evidence", "RUN")
    # DEAD also requires evidence.
    with pytest.raises(ValueError):
        add_claim(ledger, "C2", "dead without evidence", "DEAD")
    # SOURCED / ASSUMED never require evidence.
    add_claim(ledger, "C3", "sourced", "SOURCED")
    add_claim(ledger, "C4", "assumed", "ASSUMED")
    _validates(ledger)
    assert [c["id"] for c in ledger["claims"]] == ["C3", "C4"]
    # RUN with evidence is fine and lands in the ledger.
    add_claim(ledger, "C5", "run with evidence", "RUN", evidence="runs/5.json")
    _validates(ledger)
    assert [c["id"] for c in ledger["claims"]] == ["C3", "C4", "C5"]


# --------------------------------------------------------------------- build/prove


def test_built_on_rejects_unproven():
    ledger = _ledger_with(
        [
            {"id": "C1", "text": "proven", "status": "RUN", "evidence": "runs/1.json"},
            {"id": "C2", "text": "sourced", "status": "SOURCED"},
            {"id": "C3", "text": "assumed", "status": "ASSUMED"},
            {"id": "C4", "text": "dead", "status": "DEAD", "evidence": "runs/4.json"},
            {"id": "C5", "text": "also run", "status": "RUN", "evidence": "runs/5.json"},
        ]
    )
    # buildable: only RUN claims.
    assert [c["id"] for c in buildable(ledger)] == ["C1", "C5"]
    assert all(c["status"] == "RUN" for c in buildable(ledger))
    # proven-only gate passes when every named claim is RUN.
    require_proven(ledger, ["C1", "C5"])
    # any named offender raises, naming EVERY offender.
    with pytest.raises(UnprovenClaim) as exc:
        require_proven(ledger, ["C1", "C2"])
    assert exc.value.offenders == ["C2"]
    assert "C2" in exc.value.args[0]
    with pytest.raises(UnprovenClaim) as exc:
        require_proven(ledger, ["C5", "C3", "C4", "C1"])
    offenders = exc.value.offenders
    assert set(offenders) == {"C3", "C4"}
    for oid in offenders:
        assert oid in exc.value.args[0]


# --------------------------------------------------------------------- downgrade


def test_status_downgrade_allowed():
    ledger = _ledger_with(
        [
            {"id": "C1", "text": "run claim", "status": "RUN", "evidence": "runs/1.json"},
            {"id": "C2", "text": "assumed", "status": "ASSUMED"},
        ]
    )
    # Downgrade RUN -> DEAD requires evidence.
    with pytest.raises(ValueError):
        set_status(ledger, "C1", "DEAD")
    # With evidence the downgrade lands, and the claim is never removed.
    set_status(ledger, "C1", "DEAD", evidence="runs/1-failed.json")
    assert [c["id"] for c in ledger["claims"]] == ["C1", "C2"]
    dead = get_claim(ledger, "C1")
    assert dead["status"] == "DEAD"
    assert dead["evidence"] == "runs/1-failed.json"
    # It dropped off the buildable set.
    assert [c["id"] for c in buildable(ledger)] == []
    _validates(ledger)


# ------------------------------------------------------------------ round-trip


def test_save_load_roundtrip_and_atomic(tmp_path):
    bb = tmp_path / "run1"
    ledger = _ledger_with(
        [
            {"id": "C1", "text": "proven", "status": "RUN", "evidence": "runs/1.json"},
            {"id": "C2", "text": "assumed", "status": "ASSUMED"},
        ]
    )
    save_ledger(bb, ledger)
    path = bb / "claim_ledger.yaml"
    assert path.exists()
    # Atomic discipline: no leftover tmp file.
    assert not (bb / "claim_ledger.yaml.tmp").exists()
    back = load_ledger(bb)
    assert back["claims"][0]["id"] == "C1"
    assert back["claims"][0]["evidence"] == "runs/1.json"
    assert back["claims"][1]["status"] == "ASSUMED"
    _validates(back)


def test_load_ledger_absent_returns_empty(tmp_path):
    bb = tmp_path / "missing"
    assert load_ledger(bb) == {"claims": []}