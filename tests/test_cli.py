"""Tests for the CLI spine — ``proofdeck.cli`` + ``proofdeck/__main__.py``.

Coverage required by the plan (CONTRACT.md, "proofdeck/cli.py + __main__.py"):
  * ``new`` copies templates into a blackboard, freezes the contract, registers
    the run, and prints the run id + path.
  * ``status`` reports stage, status, lock state and budget remaining, newest
    run by default.
  * ``resume`` scans the registry newest-first, skips a live-locked run, and
    reclaims the newest unfinished run.
  * exit-code coverage for ``lint`` (1 / 0), ``grade`` (1 on failure, 2 on
    ``GradingRefused``), ``spike`` (0 with a non-zero child), ``receipt`` (0),
    ``ledger`` (claims + counts), and ``python -m proofdeck`` bootstrapping.

The CLI is driven in-process via ``cli.main([...])``; every test uses
``tmp_path`` and a monkeypatched ``PROOFDECK_REGISTRY`` so the real
``~/.proofdeck/run_registry.jsonl`` is never touched.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from proofdeck import approvals, cli, contract, ledger, paths, state


MIRROR_TEXT = "# Mirror\n\n## What I understood you want\n\nA CSV from a log.\n"
VERDICT_TEXT = (
    "# Verdict\n\n## Honest read\n\nPROVEN - ran it.\n\n## Options\n\n"
    "1. **Build it** - cost: an hour.\n2. **Stop here and keep what works**\n"
)


def _make_run(project, run_id, pack="packdemo", approved=False):
    """Create + register an unfinished run, returning its blackboard path.

    ``approved=True`` writes a Mirror and a Verdict and approves both (option 1),
    the way an operator would before anything is run or graded.
    """
    bb = paths.ensure(paths.blackboard(project, run_id))
    st = state.new_state(run_id, project, pack)
    state.save_state(bb, st)
    paths.register_run(run_id, project, pack)
    if approved:
        _approve_all(bb)
    return bb


def _approve_all(bb):
    (bb / "mirror.md").write_text(MIRROR_TEXT, encoding="utf-8")
    (bb / "verdict.md").write_text(VERDICT_TEXT, encoding="utf-8")
    st = approvals.approve(bb, state.load_state(bb), "mirror")
    approvals.approve(bb, st, "verdict", option=1)


def _set_registry(monkeypatch, tmp_path):
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "registry.jsonl"))


# --------------------------------------------------------------------------- new


def test_new_creates_blackboard_from_templates(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    brief = tmp_path / "brief.md"
    brief.write_text("# My goal\n")

    rc = cli.main(
        [
            "new",
            "--project",
            str(project),
            "--pack",
            "packdemo",
            "--run-id",
            "r1",
            "--brief",
            str(brief),
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert "r1" in out
    bb = paths.blackboard(project, "r1")
    assert str(bb) in out

    for name in (
        "goal.md",
        "contract.md",
        "claim_ledger.yaml",
        "harness.yaml",
        "acceptance.yaml",
        "mirror.md",
        "verdict.md",
        "state.json",
    ):
        assert (bb / name).exists(), f"missing {name}"

    # --brief became goal.md
    assert "My goal" in (bb / "goal.md").read_text(encoding="utf-8")

    st = json.loads((bb / "state.json").read_text(encoding="utf-8"))
    assert st["contract_hash"] == contract.hash_contract(bb)

    regs = paths.read_registry()
    assert any(r["run_id"] == "r1" for r in regs)


# ------------------------------------------------------------------------- status


def test_status_prints_stage_and_budget_remaining(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    _make_run(project, "run-1")
    _make_run(project, "run-2")  # newest

    rc = cli.main(["status", "--project", str(project)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "run-2" in out, "newest run should be reported by default"
    assert "run-1" not in out
    assert "stage" in out
    assert "status" in out
    assert "lock" in out
    assert "remaining" in out
    assert '"max_retries_per_module": 3' in out


# -------------------------------------------------------------------------- resume


def test_resume_picks_newest_unfinished(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    _make_run(project, "run-1")
    bb_newer = _make_run(project, "run-2")

    # Hold a LIVE lock on the NEWER run: our (alive) pid + a far-future heartbeat,
    # so it can never read as stale even with --stale 0m.
    with open(state.lock_path(bb_newer), "w", encoding="utf-8") as fh:
        json.dump(
            {"pid": os.getpid(), "created": state.now_iso(), "heartbeat": "2999-01-01T00:00:00Z"},
            fh,
        )

    rc = cli.main(["resume", "--project", str(project), "--stale", "0m"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "resumed run-1" in out, "should reclaim the newest *available* unfinished run"
    assert "stage mirror" in out
    assert "run-2" not in out, "live-locked run must be skipped, nothing printed for it"
    # resume cleared the stale lock rather than leaving one behind: the CLI does not
    # perform the resumed work, so a lock outliving its own process would be exactly
    # the leak stale-lock recovery exists to clean up.
    assert state.read_lock(paths.blackboard(project, "run-1")) is None


# ---------------------------------------------------------------------------- lint


def test_lint_exits_1_on_finding_and_0_clean(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = paths.ensure(paths.blackboard(project, "run-1"))
    (bb / "dossier.yaml").write_text("primitives: []\n", encoding="utf-8")
    (bb / "harness.yaml").write_text("pack: x\nallowlist_extra: []\n", encoding="utf-8")

    # clean: an empty specs dir has no findings -> exit 0
    rc = cli.main(["lint", "--project", str(project), "--run", "run-1"])
    capsys.readouterr()
    assert rc == 0

    # a disallowed import -> exit 1, one `file:line kind symbol` line
    (bb / "specs" / "solve.py").write_text("import requests\n", encoding="utf-8")
    rc = cli.main(["lint", "--project", str(project), "--run", "run-1"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "solve.py:1 import requests" in out


# -------------------------------------------------------------------------- grade


def test_grade_exits_1_on_failure_and_2_on_refusal(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = _make_run(project, "run-1", approved=True)
    (bb / "harness.yaml").write_text("pack: x\nmutation: {}\n", encoding="utf-8")

    # failing literal check -> failed > 0 -> exit 1
    failing = {
        "checks": [
            {
                "id": "c1",
                "cmd": [sys.executable, "-c", "import sys; sys.exit(3)"],
                "expect": {"exit_code": 0},
            }
        ]
    }
    (bb / "acceptance.yaml").write_text(
        yaml.safe_dump(failing, sort_keys=False), encoding="utf-8"
    )
    rc = cli.main(["grade", "--project", str(project), "--run", "run-1"])
    out = capsys.readouterr().out
    assert rc == 1
    assert json.loads(out)["failed"] == 1

    # an evaluator check with no --pack -> GradingRefused -> exit 2, reason on stderr
    refused = {
        "checks": [
            {
                "id": "ev",
                "evaluator_script": "check.py",
                "evaluator_sha256": "x",
                "inputs": {"cmd": [], "artifact": "a", "fixture": "f", "expected": "e"},
            }
        ]
    }
    (bb / "acceptance.yaml").write_text(
        yaml.safe_dump(refused, sort_keys=False), encoding="utf-8"
    )
    rc = cli.main(["grade", "--project", str(project), "--run", "run-1"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "pack_scripts_dir" in err


# --------------------------------------------------------------------------- spike


def test_spike_writes_run_json_and_exits_0(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    _make_run(project, "run-1", approved=True)

    rc = cli.main(
        [
            "spike",
            "--project",
            str(project),
            "--run",
            "run-1",
            "--",
            sys.executable,
            "-c",
            "import sys; sys.exit(7)",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0, "a non-zero *child* exit is data, not a CLI failure"

    bb = paths.blackboard(project, "run-1")
    papers = sorted((bb / "runs").glob("*.json"))
    assert len(papers) == 1
    assert json.loads(papers[0].read_text(encoding="utf-8"))["exit_code"] == 7
    assert json.loads(out)["exit_code"] == 7


# -------------------------------------------------------------------------- ledger


def test_ledger_prints_claims_and_counts(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    _make_run(project, "run-1")
    bb = paths.blackboard(project, "run-1")
    lg = ledger.new_ledger()
    ledger.add_claim(lg, "C1", "first thing", "RUN", evidence="runs/1.json")
    ledger.add_claim(lg, "C2", "assumed thing", "ASSUMED")
    ledger.add_claim(lg, "C3", "dead thing", "DEAD", evidence="runs/1.json")
    ledger.save_ledger(bb, lg)

    rc = cli.main(["ledger", "--project", str(project), "--run", "run-1"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "C1" in out and "first thing" in out and "RUN" in out
    for status, n in (("RUN", 1), ("ASSUMED", 1), ("DEAD", 1)):
        assert f'"{status}": {n}' in out


# ------------------------------------------------------------------------- receipt


def test_receipt_prints_text(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = paths.ensure(paths.blackboard(project, "run-1"))
    (bb / "state.json").write_text(
        json.dumps({"run_id": "run-1", "stage": "build"}), encoding="utf-8"
    )
    lg = ledger.new_ledger()
    ledger.add_claim(lg, "C1", "unproven claim", "ASSUMED")
    ledger.add_claim(lg, "C2", "proven claim", "RUN", evidence="runs/1.json")
    ledger.save_ledger(bb, lg)

    rc = cli.main(
        ["receipt", "--project", str(project), "--run", "run-1", "--artifact", "out.csv"]
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert "Failure receipt" in out
    assert "C1" in out


# -------------------------------------------------------------------------- close


def test_close_retires_a_finished_run_and_resume_skips_it(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = _make_run(project, "run-1")

    rc = cli.main(["close", "--project", str(project), "--run", "run-1"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "run-1" in out
    assert "done" in out
    assert "complete" in out

    st = state.load_state(bb)
    assert st["stage"] == "done"
    assert st["status"] == "complete"
    assert state.read_lock(bb) is None, "close must not leak a lock"

    # The point of the whole subcommand: a retired run is never resumed again.
    rc = cli.main(["resume", "--project", str(project), "--stale", "0m"])
    out = capsys.readouterr().out
    assert rc == 0
    assert out.strip() == "", "a closed run must not be resumed"


def test_close_refuses_a_live_locked_run(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = _make_run(project, "run-1")
    with open(state.lock_path(bb), "w", encoding="utf-8") as fh:
        json.dump(
            {"pid": os.getpid(), "created": state.now_iso(), "heartbeat": "2999-01-01T00:00:00Z"},
            fh,
        )

    rc = cli.main(["close", "--project", str(project), "--run", "run-1"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "locked" in err.lower()
    assert state.load_state(bb)["stage"] == "mirror", "a live run must not be touched"


# ------------------------------------------------------------------------- __main__


def test_python_dash_m_proofdeck(tmp_path, monkeypatch):
    _set_registry(monkeypatch, tmp_path)
    root = Path(__file__).resolve().parent.parent
    res = subprocess.run(
        [sys.executable, "-m", "proofdeck", "status", "--help"],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert "usage" in (res.stdout + res.stderr).lower()

# ------------------------------------------------------------- operator gates


def test_new_run_waits_for_the_mirror_in_plain_language(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    assert cli.main(["new", "--project", str(project), "--run-id", "r1"]) == 0
    out = capsys.readouterr().out
    assert "next: The agent is writing the Mirror" in out

    rc = cli.main(["status", "--project", str(project), "--run", "r1"])
    assert rc == 0 and "next: The agent is writing the Mirror" in capsys.readouterr().out


def test_spike_and_grade_refused_until_operator_approves(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = _make_run(project, "run-1")
    spike = ["spike", "--project", str(project), "--run", "run-1", "--",
             sys.executable, "-c", "print(1)"]
    grade_ = ["grade", "--project", str(project), "--run", "run-1"]

    assert cli.main(spike) == 2
    err = capsys.readouterr().err
    assert "cannot run anything yet" in err and "Mirror" in err
    assert not list((bb / "runs").glob("*.json")), "nothing may run before the Mirror"

    (bb / "mirror.md").write_text(MIRROR_TEXT, encoding="utf-8")
    assert cli.main(["approve", "mirror", "--project", str(project), "--run", "run-1"]) == 0
    assert "approved the Mirror" in capsys.readouterr().out
    assert cli.main(spike) == 0
    capsys.readouterr()

    assert cli.main(grade_) == 2, "grading needs the Verdict as well"
    assert "Verdict" in capsys.readouterr().err

    (bb / "verdict.md").write_text(VERDICT_TEXT, encoding="utf-8")
    assert cli.main(["approve", "verdict", "--project", str(project), "--run", "run-1"]) == 1
    assert "pick one of the Verdict's options" in capsys.readouterr().err
    rc = cli.main(["approve", "verdict", "--option", "1", "--project", str(project),
                   "--run", "run-1"])
    assert rc == 0 and "option 1" in capsys.readouterr().out


def test_unfilled_template_cannot_be_approved(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    cli.main(["new", "--project", str(project), "--run-id", "r1"])
    capsys.readouterr()
    rc = cli.main(["approve", "mirror", "--project", str(project), "--run", "r1"])
    assert rc == 1
    assert "blank template" in capsys.readouterr().err


def test_editing_the_mirror_after_approval_voids_it(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = _make_run(project, "run-1", approved=True)
    with open(bb / "mirror.md", "a", encoding="utf-8") as fh:
        fh.write("\nAlso: email the results to everyone.\n")

    rc = cli.main(["advance", "--to", "build", "--project", str(project), "--run", "run-1"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "changed after you approved it" in err
    assert state.load_state(bb)["stage"] == "mirror"

    rc = cli.main(["mirror", "--project", str(project), "--run", "run-1"])
    out = capsys.readouterr().out
    assert rc == 0 and "email the results" in out and "approved: no" in out


def test_advance_walks_the_stages_once_approved(tmp_path, monkeypatch, capsys):
    _set_registry(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    bb = _make_run(project, "run-1")
    base = ["--project", str(project), "--run", "run-1"]
    assert cli.main(["advance", "--to", "research", *base]) == 2
    capsys.readouterr()
    _approve_all(bb)
    for stage in ("research", "verdict", "build", "grade"):
        assert cli.main(["advance", "--to", stage, *base]) == 0
        assert f"stage: {stage}" in capsys.readouterr().out
    # Stopping never needs an approval.
    other = _make_run(project, "run-2")
    assert cli.main(["close", "--project", str(project), "--run", "run-2"]) == 0
    assert state.load_state(other)["stage"] == "done"
