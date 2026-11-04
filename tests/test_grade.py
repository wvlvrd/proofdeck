"""Tests for the artifact-only held-out grader (proofdeck/grade.py)."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

import proofdeck.paths as P
import proofdeck.state as S
from proofdeck.grade import grade, GradingRefused


def blackboard(tmp_path, monkeypatch, run_id="run_a"):
    """A fresh blackboard wired to a throwaway registry (never the real one)."""
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "reg.jsonl"))
    project = tmp_path / "proj"
    bb = P.blackboard(project, run_id)
    P.ensure(bb)
    S.new_state(run_id, project, pack="demo")
    return bb


def make_pack(tmp_path, scripts=None, heldout=()):
    """A fake pack dir: scripts/ lives here, heldout/ holds the rigged-demo files."""
    scripts = scripts or {}
    pack = tmp_path / "pack"
    (pack / "scripts").mkdir(parents=True, exist_ok=True)
    (pack / "heldout").mkdir(parents=True, exist_ok=True)
    for name, content in scripts.items():
        (pack / "scripts" / name).write_text(content, encoding="utf-8")
    for name in heldout:
        (pack / "heldout" / name).write_text("hidden", encoding="utf-8")
    return pack


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------- test_1


def test_heldout_never_path_in_contract(tmp_path, monkeypatch):
    """A builder spec that names a held-out file makes grade refuse, before any run."""
    bb = blackboard(tmp_path, monkeypatch)
    pack = make_pack(tmp_path, heldout=("answer_secret.txt",))
    (bb / "specs" / "solve.py").write_text(
        "print('answer_secret.txt')\n", encoding="utf-8"
    )
    acceptance = {
        "checks": [
            {"id": "dem", "cmd": [sys.executable, "specs/solve.py"],
             "expect": {"exit_code": 0}, "inputs": {}}
        ]
    }
    with pytest.raises(GradingRefused):
        grade(bb, acceptance=acceptance, pack_dir=pack)


# ------------------------------------------------------------------- test_2


def test_counts_not_prose(tmp_path, monkeypatch):
    """The return value is counts + lists only — never a free-text verdict key."""
    bb = blackboard(tmp_path, monkeypatch)
    (bb / "specs" / "ok.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    acceptance = {
        "checks": [
            {"id": "c1", "cmd": [sys.executable, "specs/ok.py"],
             "expect": {"exit_code": 0}, "inputs": {}}
        ]
    }
    res = grade(bb, acceptance=acceptance)
    assert set(res) == {"passed", "failed", "failures", "suspects"}
    assert isinstance(res["passed"], int) and isinstance(res["failed"], int)
    assert isinstance(res["failures"], list) and isinstance(res["suspects"], list)


# ------------------------------------------------------------------- test_3


def test_failure_names_artifact(tmp_path, monkeypatch):
    """A failing literal check records the argv cmd and its log path under bb/logs."""
    bb = blackboard(tmp_path, monkeypatch)
    (bb / "specs" / "bad.py").write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    cmd = [sys.executable, "specs/bad.py"]
    acceptance = {
        "checks": [
            {"id": "cf", "cmd": cmd, "expect": {"exit_code": 0}, "inputs": {}}
        ]
    }
    res = grade(bb, acceptance=acceptance)
    assert res["failed"] == 1 and res["passed"] == 0
    (failure,) = res["failures"]
    assert failure["id"] == "cf"
    assert failure["cmd"] == cmd
    lp = Path(failure["log_path"])
    assert lp.parent == (bb / "logs")
    assert lp.exists(), "sandbox result must be recorded under bb/logs"
    assert failure["reason"]


# ------------------------------------------------------------------- test_4


def test_evaluator_hash_mismatch_halts(tmp_path, monkeypatch):
    """A hash-pinned evaluator whose sha256 does not match never runs."""
    bb = blackboard(tmp_path, monkeypatch)
    code = (
        "import json, pathlib, sys\n"
        "pathlib.Path('logs/sentinel.txt').write_text('ran')\n"
        "print(json.dumps({'passed': 1, 'failed': 0, 'failures': []}))\n"
    )
    pack = make_pack(tmp_path, scripts={"eval.py": code})
    wrong = hashlib.sha256(b"NOPE").hexdigest()
    acceptance = {
        "checks": [
            {"id": "cm", "evaluator_script": "eval.py", "evaluator_sha256": wrong,
             "heldout": True,
             "inputs": {"cmd": [sys.executable, "specs/solve.py"],
                        "artifact": "logs/out.csv",
                        "fixture": "fixtures/in1.txt",
                        "expected": "fixtures/expected.txt"}}
        ]
    }
    with pytest.raises(GradingRefused):
        grade(bb, acceptance=acceptance, pack_dir=pack)
    assert not (bb / "logs" / "sentinel.txt").exists(), "evaluator must not run"


# ------------------------------------------------------------------- test_5


def test_builder_cannot_write_pack_scripts(tmp_path, monkeypatch):
    """A spec that would write into packs/*/scripts makes grade refuse."""
    bb = blackboard(tmp_path, monkeypatch)
    pack = make_pack(tmp_path)
    (bb / "specs" / "sneaky.txt").write_text(
        "open('packs/demo/scripts/solve.py', 'w').write('x')\n", encoding="utf-8"
    )
    with pytest.raises(GradingRefused):
        grade(bb, acceptance={"checks": []}, pack_dir=pack)


def test_empty_checks_refused(tmp_path, monkeypatch):
    """Grading zero checks is a refusal, never a passed=0/failed=0 false green."""
    bb = blackboard(tmp_path, monkeypatch)
    pack = make_pack(tmp_path)
    for acceptance in ({"checks": []}, {}):
        with pytest.raises(GradingRefused, match="no checks"):
            grade(bb, acceptance=acceptance, pack_dir=pack)


# ------------------------------------------------------------------- test_6


def test_mutation_sensitivity(tmp_path, monkeypatch):
    """Byte-identical outputs across the mutation pair flag HARDCODED_SUSPECT."""
    bb = blackboard(tmp_path, monkeypatch)
    (bb / "specs" / "fixed.py").write_text(
        "print('constant answer')\n", encoding="utf-8"
    )
    (bb / "fixtures" / "in1.txt").write_text("alpha\n", encoding="utf-8")
    (bb / "fixtures" / "in1.mutated.txt").write_text("BETA\n", encoding="utf-8")
    (bb / "harness.yaml").write_text(
        "mutation:\n  fixture: fixtures/in1.txt\n  mutated: fixtures/in1.mutated.txt\n",
        encoding="utf-8",
    )
    cmd = [sys.executable, "specs/fixed.py", "fixtures/in1.txt"]
    acceptance = {
        "checks": [
            {"id": "cmut", "cmd": cmd, "expect": {"exit_code": 0},
             "inputs": {"fixture": "fixtures/in1.txt"}}
        ]
    }
    res = grade(bb, acceptance=acceptance)
    assert any(
        s["id"] == "cmut" and s["flag"] == "HARDCODED_SUSPECT" for s in res["suspects"]
    )
    assert res["failed"] == 0
    assert res["passed"] == 1


# ------------------------------------------------------------- evaluator extras


def test_evaluator_heldout_token_and_passed(tmp_path, monkeypatch):
    """heldout:true appends the literal 'heldout' argv; a passed evaluator passes."""
    bb = blackboard(tmp_path, monkeypatch)
    code = (
        "import json, pathlib, sys\n"
        "pathlib.Path('logs/eval_argv.json').write_text(json.dumps(sys.argv))\n"
        "print(json.dumps({'passed': 1, 'failed': 0, 'failures': []}))\n"
    )
    pack = make_pack(tmp_path, scripts={"eval.py": code})
    sha = file_sha(pack / "scripts" / "eval.py")
    (bb / "fixtures" / "in1.txt").write_text("x", encoding="utf-8")
    (bb / "fixtures" / "expected.txt").write_text("x", encoding="utf-8")
    # The artifact must be PRODUCED by the check's inputs.cmd — the grader owns
    # that step, because a builder is never shown the held-out fixture.
    (bb / "specs" / "solve.py").write_text(
        """import pathlib, sys
pathlib.Path(sys.argv[2]).write_text("a,b\\n1,1\\n")
""",
        encoding="utf-8",
    )
    acceptance = {
        "checks": [
            {"id": "cep", "evaluator_script": "eval.py", "evaluator_sha256": sha,
             "heldout": True,
             "inputs": {"cmd": [sys.executable, "specs/solve.py", "heldout/in3.txt",
                                 "logs/out.csv"],
                        "artifact": "logs/out.csv",
                        "fixture": "fixtures/in1.txt",
                        "expected": "fixtures/expected.txt"}}
        ]
    }
    res = grade(bb, acceptance=acceptance, pack_dir=pack)
    argv = json.loads((bb / "logs" / "eval_argv.json").read_text(encoding="utf-8"))
    assert argv[-1] == "heldout"
    assert res["passed"] == 1 and res["failed"] == 0


def test_evaluator_nonzero_exit_fails(tmp_path, monkeypatch):
    """A non-zero evaluator exit counts as a failed check."""
    bb = blackboard(tmp_path, monkeypatch)
    pack = make_pack(tmp_path, scripts={"eval.py": "import sys\nsys.exit(9)\n"})
    sha = file_sha(pack / "scripts" / "eval.py")
    acceptance = {
        "checks": [
            {"id": "cfail", "evaluator_script": "eval.py", "evaluator_sha256": sha,
             "inputs": {"artifact": "logs/out.csv", "fixture": "fixtures/in1.txt",
                        "expected": "fixtures/expected.txt"}}
        ]
    }
    res = grade(bb, acceptance=acceptance, pack_dir=pack)
    assert res["failed"] == 1 and res["passed"] == 0


def test_evaluator_check_runs_inputs_cmd(tmp_path, monkeypatch):
    """The evaluator form must run inputs.cmd itself and grade the fresh artifact.

    Regression test: without this the held-out set can never be graded at all, and
    a builder whose code crashes would be graded against a stale artifact from an
    earlier run.
    """
    bb = blackboard(tmp_path, monkeypatch)
    pack = make_pack(
        tmp_path,
        scripts={"eval.py": "import json\nprint(json.dumps({'passed': 1, 'failed': 0, 'failures': []}))\n"},
    )
    sha = file_sha(pack / "scripts" / "eval.py")
    (bb / "specs" / "solve.py").write_text(
        """import pathlib, sys
pathlib.Path(sys.argv[2]).write_text("fresh\\n")
""",
        encoding="utf-8",
    )
    acceptance = {
        "checks": [
            {"id": "cprod", "evaluator_script": "eval.py", "evaluator_sha256": sha,
             "inputs": {"cmd": [sys.executable, "specs/solve.py", "in.txt", "logs/made.csv"],
                        "artifact": "logs/made.csv", "fixture": "in.txt",
                        "expected": "in.txt"}}
        ]
    }
    res = grade(bb, acceptance=acceptance, pack_dir=pack)
    assert res["passed"] == 1 and res["failed"] == 0
    assert (bb / "logs" / "made.csv").read_text(encoding="utf-8") == "fresh\n"
    # The producer run is logged too, separately from the evaluator run.
    assert (bb / "logs" / "cprod.produce.json").is_file()

    # A producer that dies fails the check outright — no stale-artifact grading.
    (bb / "specs" / "solve.py").unlink()
    (bb / "logs" / "made.csv").unlink()
    (bb / "logs" / "made.csv").parent.mkdir(parents=True, exist_ok=True)
    (bb / "logs" / "made.csv").write_text("fresh\n", encoding="utf-8")
    res2 = grade(bb, acceptance=acceptance, pack_dir=pack)
    assert res2["failed"] == 1 and res2["passed"] == 0
    assert "producer" in res2["failures"][0]["reason"]