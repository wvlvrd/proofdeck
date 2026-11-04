"""Tests for the ``<ROOT>`` token expansion in the acceptance checks.

The existing grader tests and the judge all run packs that contain no ``<ROOT>``, so
they would stay green even if this feature were entirely broken. These tests exercise
the feature itself: expansion, the two refusal paths, and the ownership guard.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

import proofdeck.paths as P
import proofdeck.state as S
from proofdeck.grade import ROOT_TOKEN, GradingRefused, grade


def blackboard(tmp_path, monkeypatch, run_id="run_root"):
    """A fresh blackboard wired to a throwaway registry (never the real one)."""
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "reg.jsonl"))
    project = tmp_path / "proj"
    bb = P.blackboard(project, run_id)
    P.ensure(bb)
    S.new_state(run_id, project, pack="demo")
    return bb, project


def make_pack(tmp_path, scripts=None, heldout=()):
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


# ------------------------------------------------------- expansion in a literal cmd


def test_root_token_expands_in_literal_cmd(tmp_path, monkeypatch):
    """<ROOT>/probe.txt reaches the child as the real project path, and the check passes."""
    bb, project = blackboard(tmp_path, monkeypatch)
    (project / "probe.txt").write_text("hello-root\n", encoding="utf-8")
    acceptance = {
        "checks": [
            {
                "id": "root_cmd",
                "cmd": [
                    sys.executable,
                    "-c",
                    "import sys;print(open(sys.argv[1]).read().strip())",
                    "<ROOT>/probe.txt",
                ],
                "expect": {"exit_code": 0, "stdout_contains": "hello-root"},
                "inputs": {},
            }
        ]
    }
    res = grade(bb, acceptance=acceptance, project=project)
    assert res["failed"] == 0
    assert res["passed"] == 1


# ------------------------------------------------------------------- the refusals


def test_root_token_without_project_is_refused(tmp_path, monkeypatch):
    """An unresolvable token refuses the run instead of running a broken command."""
    bb, _ = blackboard(tmp_path, monkeypatch)
    acceptance = {
        "checks": [
            {"id": "root_cmd", "cmd": [sys.executable, "-c", "pass", "<ROOT>/x.txt"],
             "expect": {"exit_code": 0}, "inputs": {}}
        ]
    }
    with pytest.raises(GradingRefused):
        grade(bb, acceptance=acceptance)


def test_unknown_token_is_refused(tmp_path, monkeypatch):
    """A typo (<PY>, <ROOTS>) fails loudly rather than becoming a literal filename."""
    bb, project = blackboard(tmp_path, monkeypatch)
    acceptance = {
        "checks": [
            {"id": "typo", "cmd": [sys.executable, "-c", "pass", "<PY>/x.py"],
             "expect": {"exit_code": 0}, "inputs": {}}
        ]
    }
    with pytest.raises(GradingRefused):
        grade(bb, acceptance=acceptance, project=project)


# ------------------------------------------------- expansion reaches the evaluator


def test_root_token_expands_in_evaluator_fixture(tmp_path, monkeypatch):
    """The evaluator receives the expanded fixture path in argv, not the raw token."""
    bb, project = blackboard(tmp_path, monkeypatch)
    (project / "heldout").mkdir(parents=True, exist_ok=True)
    (project / "heldout" / "f.txt").write_text("x\n", encoding="utf-8")
    script = (
        "import json,sys\n"
        "print(json.dumps({'passed': 1, 'failed': 0, 'failures': [sys.argv[2]]}))\n"
    )
    pack = make_pack(tmp_path, scripts={"check_echo.py": script})
    acceptance = {
        "checks": [
            {
                "id": "ev",
                "evaluator_script": "check_echo.py",
                "evaluator_sha256": file_sha(pack / "scripts" / "check_echo.py"),
                "heldout": True,
                "inputs": {"fixture": "<ROOT>/heldout/f.txt"},
            }
        ]
    }
    res = grade(bb, acceptance=acceptance, pack_dir=pack, project=project)
    assert res["failed"] == 0 and res["passed"] == 1
    logged = json.loads((bb / "logs" / "ev.json").read_text(encoding="utf-8"))
    assert ROOT_TOKEN not in " ".join(logged["cmd"])
    assert str(project / "heldout" / "f.txt").replace("\\", "/") in [
        a.replace("\\", "/") for a in logged["cmd"]
    ]


# ------------------------------------------------------ the ownership guard holds


def test_ownership_guard_refuses_templated_pack_scripts(tmp_path, monkeypatch):
    """A spec naming <ROOT>/harness_pack/scripts is refused exactly like the absolute
    form. The pack lives inside the project root, which is the real layout."""
    bb, project = blackboard(tmp_path, monkeypatch)
    pack = project / "harness_pack"
    (pack / "scripts").mkdir(parents=True, exist_ok=True)
    (pack / "heldout").mkdir(parents=True, exist_ok=True)
    (bb / "specs" / "solve.py").write_text(
        "print('<ROOT>/harness_pack/scripts/check_x.py')\n", encoding="utf-8"
    )
    acceptance = {"checks": []}
    with pytest.raises(GradingRefused):
        grade(bb, acceptance=acceptance, pack_dir=pack, project=project)


def test_ownership_guard_still_refuses_absolute_pack_scripts(tmp_path, monkeypatch):
    """The pre-existing absolute-path protection is not weakened by the change."""
    bb, project = blackboard(tmp_path, monkeypatch)
    pack = project / "harness_pack"
    (pack / "scripts").mkdir(parents=True, exist_ok=True)
    (bb / "specs" / "solve.py").write_text(
        "print('%s/check_x.py')\n" % (pack / "scripts").as_posix(), encoding="utf-8"
    )
    acceptance = {"checks": []}
    with pytest.raises(GradingRefused):
        grade(bb, acceptance=acceptance, pack_dir=pack, project=project)