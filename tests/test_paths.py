"""Tests for the blackboard path spine — ``proofdeck.paths``.

Coverage required by the plan:
  * blackboard layout + ensure()'s exact subdir set
  * registry_path() honouring the PROOFDECK_REGISTRY override
  * register_run() being strictly append-only (one JSONL line per run)
"""

import json
from pathlib import Path

import pytest

from proofdeck import paths


def test_blackboard_layout(tmp_path):
    project = tmp_path / "proj"  # stand-in for C:/tmp/proj
    run_id = "r1"

    bb = paths.blackboard(project, run_id)
    assert bb == project / ".proofdeck" / "runs" / "r1"

    # ensure() creates the blackboard and exactly the declared subdirs.
    created = paths.ensure(bb)
    assert created == bb
    assert bb.is_dir()
    created_subdirs = sorted(p.name for p in bb.iterdir())
    assert created_subdirs == sorted(paths.SUBDIRS)
    assert set(paths.SUBDIRS) == {
        "fixtures",
        "specs",
        "runs",
        "logs",
        "receipts",
    }
    for sub in paths.SUBDIRS:
        assert (bb / sub).is_dir()


def test_registry_path(monkeypatch, tmp_path):
    monkeypatch.delenv("PROOFDECK_REGISTRY", raising=False)
    assert paths.registry_path() == Path.home() / ".proofdeck" / "run_registry.jsonl"

    override = tmp_path / "reg.jsonl"
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(override))
    assert paths.registry_path() == override


def test_state_dir_override(monkeypatch, tmp_path):
    """PROOFDECK_STATE_DIR renames the state dir everywhere; unset keeps .proofdeck."""
    monkeypatch.delenv("PROOFDECK_REGISTRY", raising=False)
    monkeypatch.setenv("PROOFDECK_STATE_DIR", ".harness")
    project = tmp_path / "proj"
    bb = paths.ensure(paths.blackboard(project, "r1"))
    assert bb == project / ".harness" / "runs" / "r1"
    assert list(paths.iter_blackboards(project)) == [bb]
    assert paths.registry_path() == Path.home() / ".harness" / "run_registry.jsonl"

    monkeypatch.delenv("PROOFDECK_STATE_DIR")
    assert paths.blackboard(project, "r1") == project / ".proofdeck" / "runs" / "r1"


def test_register_run_appends_line(monkeypatch, tmp_path):
    registry = tmp_path / "registry.jsonl"
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(registry))
    project = tmp_path / "proj"

    paths.register_run("r1", project, "demo-pack")
    assert registry.is_file()

    data = registry.read_bytes()
    lines = [ln for ln in data.splitlines() if ln.strip()]
    assert len(lines) == 1, "registering r1 must append exactly one line"
    record = json.loads(lines[0])
    assert set(record) == {"run_id", "project", "pack", "created"}
    assert record["run_id"] == "r1"
    assert record["project"] == str(project)
    assert record["pack"] == "demo-pack"
    assert isinstance(record["created"], str) and record["created"]

    # The byte content of the first (only) line, to prove idempotency of r1.
    first_line_bytes = data.splitlines(keepends=True)[0]

    # Registering a second run appends a second line and never rewrites the first.
    paths.register_run("r2", project, "demo-pack")
    after = registry.read_bytes()
    assert len([ln for ln in after.splitlines() if ln.strip()]) == 2
    reconstructed_first = after.splitlines(keepends=True)[0]
    assert reconstructed_first == first_line_bytes, (
        "registering r2 must leave r1's registry line byte-identical"
    )

    # read_registry returns both, oldest first.
    registry_records = paths.read_registry()
    assert [r["run_id"] for r in registry_records] == ["r1", "r2"]