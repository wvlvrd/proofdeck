"""Tests for ``proofdeck.receipts`` — one culprit claim, then one number.

Agent M. The receipt is read by a non-technical operator, so it must name a
single unproven claim and end with a menu where a lone number is the only
expected reply. It never says \"something went wrong\".

Culprit selection (frozen in CONTRACT.md):
* the LAST claim in ``ledger[\"claims\"]`` whose status is not ``RUN`` and which
  is named in the chain recorded at ``bb/logs/<artifact stem>.chain.json``
  (a JSON list of claim ids);
* if that file is absent or names no unproven claim, fall back to the ledger's
  last non-``RUN`` claim;
* raise ``NoCulprit`` only when the ledger has no non-``RUN`` claim at all.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from proofdeck import menus, receipts


def _claim(cid: str, status: str, text: str = "a claim", evidence: str | None = None) -> dict:
    c = {"id": cid, "text": text, "status": status}
    if evidence:
        c["evidence"] = evidence
    return c


def _chain(bb: Path, stem: str, ids: list[str]) -> None:
    logdir = bb / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    (logdir / f"{stem}.chain.json").write_text(json.dumps(ids), encoding="utf-8")


def test_receipt_names_claim(tmp_path):
    # --- primary: chain reaches claim C7 with status SOURCED ---
    bb1 = tmp_path / "bb1"
    artifact1 = bb1 / "out.json"
    _chain(bb1, "out", ["C1", "C4", "C7"])
    ledger1 = {
        "claims": [
            _claim("C1", "RUN", evidence="runs/1.json"),
            _claim("C7", "SOURCED", text="the API is actually that shape", evidence="https://docs.example/x"),
            _claim("C4", "RUN", evidence="runs/2.json"),
        ]
    }
    text = receipts.build_receipt(bb1, artifact1, ledger1)
    assert "C7" in text
    assert "the API is actually that shape" in text
    assert "SOURCED" in text
    assert "https://docs.example/x" in text
    assert str(artifact1) in text
    assert f"C7 → {artifact1}" in text

    # --- fallback: chain names NO unproven claim -> last non-RUN claim ---
    bb2 = tmp_path / "bb2"
    artifact2 = bb2 / "out.json"
    _chain(bb2, "out", ["C1", "C4"])
    ledger2 = {
        "claims": [
            _claim("C1", "RUN", evidence="runs/1.json"),
            _claim("C4", "RUN", evidence="runs/2.json"),
            _claim("C9", "ASSUMED", text="last non-run claim here", evidence="goal.md"),
        ]
    }
    text2 = receipts.build_receipt(bb2, artifact2, ledger2)
    assert "C9" in text2
    assert "last non-run claim here" in text2

    # --- no culprit: ledger has only RUN claims ---
    bb3 = tmp_path / "bb3"
    artifact3 = bb3 / "out.json"
    _chain(bb3, "out", ["C1", "C4"])
    ledger3 = {
        "claims": [
            _claim("C1", "RUN", evidence="runs/1.json"),
            _claim("C4", "RUN", evidence="runs/2.json"),
        ]
    }
    with pytest.raises(receipts.NoCulprit):
        receipts.build_receipt(bb3, artifact3, ledger3)


def test_receipt_offers_menu(tmp_path):
    bb = tmp_path
    artifact = bb / "out.json"
    _chain(bb, "out", ["C7"])
    ledger = {"claims": [_claim("C7", "SOURCED", text="an unproven claim", evidence="runs/7.json")]}

    text = receipts.build_receipt(bb, artifact, ledger)  # menu defaults

    # the email body names the artifact and never goes vague
    assert "something went wrong" not in text.lower()
    assert str(artifact) in text

    # a rendered menu of at most 3 options, one of which is the stop option
    stop_line = [ln for ln in text.splitlines() if "Stop and keep what works" in ln]
    assert len(stop_line) == 1
    assert menus.STOP_ID == "stop"
    numbered = [ln for ln in text.splitlines() if _is_numbered(ln)]
    assert len(numbered) <= 3
    # the menu is the tail of the message: a lone number is the only reply
    assert "Reply with a number" in text


def _is_numbered(line: str) -> bool:
    head = line.split(".")
    return bool(head and head[0].strip().isdigit())