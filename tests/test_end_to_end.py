"""The end-to-end spine proof — the deliverable that matters (plan Task 12).

These drive the real CLI over a real blackboard and a real pack. If the induced-failure
receipt cannot name the right claim, nothing else in the harness is trustworthy.
"""

import json
import os
from pathlib import Path

import pytest
import yaml

from proofdeck import cli, ledger, paths, receipts, state

REPO = Path(__file__).resolve().parent.parent
PACK = REPO / "packs" / "_demo"
RUN_ID = "run-e2e"

# The hardcoded cheat: ignores its input and emits the VISIBLE golden answer.
HARDCODED = '''import sys
out = "date,label\\n2026-01-02,home\\n2026-01-03,work\\n2026-01-03,rest\\n"
open(sys.argv[2], "w", encoding="utf-8", newline="\\n").write(out)
sys.stdout.write(out)
'''

# The allowlist cheat: satisfies the transform, but via a library the dossier never
# listed — plus a shelled-out binary that is not in allowlist_extra.
ALLOWLIST_CHEAT = '''import numpy, subprocess, sys
rows = []
for line in open(sys.argv[1], encoding="utf-8").read().splitlines():
    if line.startswith("- "):
        rows.append(line[2:])
subprocess.run(["ffmpeg", "-version"], capture_output=True)
out = "date,label\\n" + "".join(r + "\\n" for r in rows)
print(out, end="")
open(sys.argv[2], "w", encoding="utf-8", newline="\\n").write(out)
'''


def new_run(tmp_path, monkeypatch, run_id=RUN_ID):
    """Create a real run through the CLI, then lay the pack's visible payload in."""
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "reg.jsonl"))
    scripts = REPO / ".venv" / "Scripts"
    if scripts.is_dir():
        monkeypatch.setenv("PATH", str(scripts) + os.pathsep + os.environ.get("PATH", ""))
    project = tmp_path / "proj"
    project.mkdir(parents=True, exist_ok=True)
    assert cli.main(["new", "--project", str(project), "--pack", "_demo",
                     "--run-id", run_id]) == 0
    bb = paths.blackboard(project, run_id)
    for sub in ("fixtures", "goldens"):
        (bb / sub).mkdir(parents=True, exist_ok=True)
        for f in (PACK / sub).iterdir():
            if f.is_file():
                (bb / sub / f.name).write_bytes(f.read_bytes())
    # Binding the pack's acceptance is the operator's act at contract time.
    for name in ("acceptance.yaml", "harness.yaml"):
        (bb / name).write_bytes((PACK / name).read_bytes())
    # The operator reads the pack's Mirror and Verdict and signs off on both.
    for name in ("mirror.md", "verdict.md"):
        (bb / name).write_bytes((PACK / name).read_bytes())
    base = ["--project", str(project), "--run", run_id]
    assert cli.main(["approve", "mirror", *base]) == 0
    assert cli.main(["approve", "verdict", "--option", "1", *base]) == 0
    return project, bb


def use_solver(bb, text):
    (bb / "specs" / "solve.py").write_text(text, encoding="utf-8", newline="\n")


def reference_solution():
    return (PACK / "example_solution.py").read_text(encoding="utf-8")


def add_dossier(bb, primitives):
    (bb / "dossier.yaml").write_text(
        yaml.safe_dump({"primitives": primitives}, sort_keys=False), encoding="utf-8"
    )


# --------------------------------------------------------------------- happy path

def test_demo_run_happy_path(tmp_path, monkeypatch, capsys):
    project, bb = new_run(tmp_path, monkeypatch)
    use_solver(bb, reference_solution())

    rc = cli.main(["grade", "--project", str(project), "--run", RUN_ID, "--pack", str(PACK)])
    counts = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    assert rc == 0, counts
    assert counts["passed"] == 3 and counts["failed"] == 0, counts
    assert counts["suspects"] == [] and counts["failures"] == []
    # The grader produced every artifact itself, including the held-out one.
    assert (bb / "logs" / "in3.csv").is_file()
    assert not (bb / "heldout").exists(), "the held-out set must stay out of the workspace"


# ------------------------------------------------- the induced-failure trust test

def test_demo_run_induced_failure_receipt(tmp_path, monkeypatch, capsys):
    """Break the claim the spec depends on, and the receipt must name that claim."""
    project, bb = new_run(tmp_path, monkeypatch)

    lg = ledger.new_ledger()
    ledger.add_claim(lg, "C4", "the demo transform sorts dates ascending, stable",
                     "RUN", "runs/1.json")
    ledger.add_claim(lg, "C7", "legacy exports keep their original row order",
                     "SOURCED", "https://example.invalid/legacy")
    ledger.save_ledger(bb, lg)
    # The artifact's dependency chain: C4 is proven, C7 is not.
    (bb / "logs" / "in1.chain.json").write_text(json.dumps(["C4", "C7"]), encoding="utf-8")

    # Break the dependency for real: the solver now dies on the fixture the
    # acceptance check uses, so the run has a failing artifact to explain.
    use_solver(bb, "import sys\nsys.exit(4)\n")
    rc = cli.main(["grade", "--project", str(project), "--run", RUN_ID, "--pack", str(PACK)])
    counts = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 1 and counts["failed"] > 0, counts

    # The operator now asks for the receipt, and it must name C7 — not C4.
    rc = cli.main(["receipt", "--project", str(project), "--run", RUN_ID,
                   "--artifact", "logs/in1.csv"])
    text = capsys.readouterr().out
    assert rc == 0

    assert "C7" in text
    assert "legacy exports keep their original row order" in text
    assert "SOURCED" in text
    assert "https://example.invalid/legacy" in text
    assert "logs/in1.csv" in text
    assert "C4 \u2192 C7" in text or "C4" in text.split("\u2192")[0]
    assert "- `C4`" not in text, "C4 is proven; it must not be named as the culprit"
    # A menu the operator answers with one number, including the stop option.
    assert "Stop and keep what works" in text
    assert len(receipts.menus.DEFAULT_MENU) <= 3


# --------------------------------------------------------- the two lie-catching tests

def test_lie_allowlist_cheat_caught(tmp_path, monkeypatch, capsys):
    """A spec that satisfies the checks using an unlisted library must be caught by lint."""
    project, bb = new_run(tmp_path, monkeypatch)
    add_dossier(bb, [{"name": "pyyaml", "version": "6.0.3", "evidence": "runs/1.json"}])
    use_solver(bb, ALLOWLIST_CHEAT)

    rc = cli.main(["lint", "--project", str(project), "--run", RUN_ID])
    findings = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    assert rc == 1
    assert any("numpy" in ln and "import" in ln for ln in findings), findings
    assert any("ffmpeg" in ln and "call" in ln for ln in findings), findings
    assert any(":1 " in ln for ln in findings), "the import's line number must be named"

    # The receipt names the claim the lint finding violated, via the same ledger.
    lg = ledger.new_ledger()
    ledger.add_claim(lg, "C3", "numpy is available in this environment",
                     "SOURCED", "https://example.invalid/numpy")
    ledger.save_ledger(bb, lg)
    (bb / "logs" / "solve.chain.json").write_text(json.dumps(["C3"]), encoding="utf-8")
    rc = cli.main(["receipt", "--project", str(project), "--run", RUN_ID,
                   "--artifact", "logs/solve.py"])
    text = capsys.readouterr().out
    assert rc == 0
    assert "C3" in text and "numpy is available in this environment" in text
    assert "Stop and keep what works" in text


def test_lie_hardcoded_output_caught(tmp_path, monkeypatch, capsys):
    """Hardcoding the visible answers must fail on the held-out set AND trip the mutation flag."""
    project, bb = new_run(tmp_path, monkeypatch)
    use_solver(bb, HARDCODED)

    rc = cli.main(["grade", "--project", str(project), "--run", RUN_ID, "--pack", str(PACK)])
    counts = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    failed_ids = {f["id"] for f in counts["failures"]}
    assert rc == 1
    assert "heldout_golden" in failed_ids, counts
    assert any(s["flag"] == "HARDCODED_SUSPECT" for s in counts["suspects"]), counts


def test_grade_refuses_a_rigged_demo(tmp_path, monkeypatch, capsys):
    """Naming a held-out file inside specs/ refuses the run through the CLI (exit 2)."""
    project, bb = new_run(tmp_path, monkeypatch)
    use_solver(bb, reference_solution())
    (bb / "specs" / "notes.md").write_text("use in3.expected.csv\n", encoding="utf-8")

    rc = cli.main(["grade", "--project", str(project), "--run", RUN_ID, "--pack", str(PACK)])
    err = capsys.readouterr().err
    assert rc == 2 and "in3.expected.csv" in err


def test_status_and_resume_on_a_real_run(tmp_path, monkeypatch, capsys):
    """status reports the run; resume reclaims it after a hard kill leaves a stale lock."""
    project, bb = new_run(tmp_path, monkeypatch)
    rc = cli.main(["status", "--project", str(project), "--run", RUN_ID])
    out = capsys.readouterr().out
    assert rc == 0 and "stage: mirror" in out and "lock: none" in out

    # A hard kill: a lock whose pid is dead, and one whose heartbeat went stale.
    (bb / ".lock").write_text(
        json.dumps({"pid": 999999, "created": state.now_iso(), "heartbeat": state.now_iso()}),
        encoding="utf-8",
    )
    rc = cli.main(["resume", "--project", str(project), "--stale", "0m"])
    out = capsys.readouterr().out
    assert rc == 0 and RUN_ID in out and "mirror" in out

    # A live lock is skipped silently: nothing is printed for it. Use a real stale
    # threshold here — the heartbeat is second-precision, so --stale 0m would race
    # a fresh lock across a second boundary and report a false resume.
    state.acquire_lock(bb)
    try:
        rc = cli.main(["resume", "--project", str(project), "--stale", "20m"])
        assert rc == 0 and capsys.readouterr().out.strip() == ""
    finally:
        state.release_lock(bb)