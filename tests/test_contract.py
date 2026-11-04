"""Tests for contract freeze and verification (proofdeck/contract.py)."""

import pytest

from proofdeck import contract, paths, state


def blackboard(tmp_path, monkeypatch, run_id="r1"):
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "reg.jsonl"))
    project = tmp_path / "proj"
    bb = paths.ensure(paths.blackboard(project, run_id))
    state.save_state(bb, state.new_state(run_id, project, "_demo"))
    return bb


def test_freeze_records_hash_and_verify_passes(tmp_path, monkeypatch):
    bb = blackboard(tmp_path, monkeypatch)
    (bb / "contract.md").write_text("# Contract\nv1\n", encoding="utf-8")

    frozen = contract.freeze(bb)
    assert frozen["contract_hash"] == contract.hash_contract(bb)
    assert contract.hash_contract(bb) == contract.hash_contract(bb)

    ok, recorded, actual = contract.verify(bb)
    assert ok is True and recorded == actual
    contract.require_match(bb)  # does not raise


def test_edit_after_freeze_is_visible(tmp_path, monkeypatch):
    bb = blackboard(tmp_path, monkeypatch)
    (bb / "contract.md").write_text("# Contract\nv1\n", encoding="utf-8")
    contract.freeze(bb)

    (bb / "contract.md").write_text("# Contract\nv1 + a scope change\n", encoding="utf-8")
    ok, recorded, actual = contract.verify(bb)
    assert ok is False and recorded != actual
    with pytest.raises(contract.ContractChanged) as exc:
        contract.require_match(bb)
    assert recorded in str(exc.value)


def test_missing_contract_is_not_a_false_pass(tmp_path, monkeypatch):
    bb = blackboard(tmp_path, monkeypatch)
    assert contract.hash_contract(bb) == ""
    # "" == "" must not read as a valid frozen contract.
    ok, _, _ = contract.verify(bb)
    assert ok is False

    frozen = contract.freeze(bb)
    assert frozen["contract_hash"] == ""
    with pytest.raises(contract.ContractChanged):
        contract.require_match(bb)


def test_freeze_needs_a_state(tmp_path, monkeypatch):
    bb = paths.ensure(paths.blackboard(tmp_path / "proj", "r9"))
    (bb / "contract.md").write_text("# Contract\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        contract.freeze(bb)  # no state.json exists for this run