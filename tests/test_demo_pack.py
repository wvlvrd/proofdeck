"""End-to-end demo pack tests (packs/_demo, Agent D).

These prove the harness spine works for a fully judgeable deterministic pack: a
text->CSV transform evaluated by a hash-pinned evaluator, run through
``proofdeck.grade.grade``, with a held-out set and a mutation-sensitivity flag.

Every blackboard is built under ``tmp_path`` and the registry is pointed at a
throwaway file with the ``PROOFDECK_REGISTRY`` env var — never the real
``~/.proofdeck/run_registry.jsonl``.
"""

import hashlib
import json
import os
from pathlib import Path

import jsonschema
import pytest
import yaml

import proofdeck.paths as P
import proofdeck.state as S
from proofdeck.grade import grade

REPO = Path(__file__).resolve().parent.parent
PACK = REPO / "packs" / "_demo"
SCHEMAS = REPO / "schemas"

# Check ids: one literal check (the only form mutation sensitivity can fire on)
# plus the two evaluator-form checks.
LITERAL_CHECK_IDS = {"visible_stdout"}
EVALUATOR_CHECK_IDS = {"visible_golden", "heldout_golden"}
REQUIRED_CHECK_IDS = LITERAL_CHECK_IDS | EVALUATOR_CHECK_IDS

# A deliberately hardcoded solution: ignores its input, emits the visible
# golden answer. It must fail the held-out check and trip HARDCODED_SUSPECT.
HARDCODED = '''import sys
out = "date,label\\n2026-01-02,home\\n2026-01-03,work\\n2026-01-03,rest\\n"
open(sys.argv[2], "w", encoding="utf-8", newline="\\n").write(out)
sys.stdout.write(out)
'''


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_bb(tmp_path, monkeypatch, run_id="run_demo"):
    """A fresh blackboard; PROOFDECK_REGISTRY always points at a throwaway file.

    The pinned acceptance uses a bare ``python`` argv with cwd == the
    blackboard, so a working ``python`` must resolve on PATH no matter how the
    test runner was invoked — prepend the venv's Scripts dir just in case.
    """
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "reg.jsonl"))
    scripts_dir = REPO / ".venv" / "Scripts"
    if scripts_dir.is_dir():
        monkeypatch.setenv(
            "PATH", str(scripts_dir) + os.pathsep + os.environ.get("PATH", "")
        )
    project = tmp_path / "proj"
    bb = P.blackboard(project, run_id)
    P.ensure(bb)
    S.new_state(run_id, project, pack="_demo")
    return bb


def install_pack_payload(bb):
    """Copy the pack's VISIBLE payload + manifests into a blackboard.

    The acceptance paths for fixtures/ and goldens/ are relative to the blackboard
    (the cwd of every check the grader runs), so a real run lays the visible
    payload out here. ``heldout/`` is deliberately NOT copied: the builder works
    inside the blackboard, so a held-out set stored there would be readable by the
    thing being graded, and the acceptance references it by absolute pack path.
    """
    for sub in ("fixtures", "goldens"):
        src = PACK / sub
        dst = bb / sub
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.iterdir():
                if f.is_file():
                    (dst / f.name).write_bytes(f.read_bytes())
    (bb / "harness.yaml").write_bytes((PACK / "harness.yaml").read_bytes())
    (bb / "acceptance.yaml").write_bytes((PACK / "acceptance.yaml").read_bytes())


def use_solver(bb, text):
    """Write the solution under the blackboard's specs/ (where the grader looks)."""
    (bb / "specs" / "solve.py").write_text(text, encoding="utf-8", newline="\n")


def pack_acceptance():
    return yaml.safe_load((PACK / "acceptance.yaml").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# 1. Pack manifests validate against the schemas
# --------------------------------------------------------------------------- #

def test_pack_manifests_validate_against_schemas():
    harness_schema = json.loads((SCHEMAS / "harness.schema.json").read_text("utf-8"))
    acc_schema = json.loads((SCHEMAS / "acceptance.schema.json").read_text("utf-8"))

    harness = yaml.safe_load((PACK / "harness.yaml").read_text("utf-8"))
    acc = pack_acceptance()

    jsonschema.validate(instance=harness, schema=harness_schema)
    jsonschema.validate(instance=acc, schema=acc_schema)

    # The contract pins both the pack name and the exact check ids/forms.
    assert harness["pack"] == "_demo"
    ids = {c["id"] for c in acc["checks"]}
    assert ids == REQUIRED_CHECK_IDS
    literal = [c for c in acc["checks"] if c["id"] in LITERAL_CHECK_IDS]
    evaluator = [c for c in acc["checks"] if c["id"] in EVALUATOR_CHECK_IDS]
    # Exactly one form per check, never both.
    assert all("expect" in c and "evaluator_script" not in c for c in literal)
    assert all("evaluator_script" in c and "expect" not in c for c in evaluator)
    assert any(c["id"] == "heldout_golden" and c["heldout"] is True for c in evaluator)


# --------------------------------------------------------------------------- #
# 2. Pinned evaluator hash matches the shipped script
# --------------------------------------------------------------------------- #

def test_evaluator_sha256_matches_shipped_script():
    shipped = file_sha(PACK / "scripts" / "check_csv.py")
    evaluator_checks = [c for c in pack_acceptance()["checks"] if c["id"] in EVALUATOR_CHECK_IDS]
    assert evaluator_checks
    for c in evaluator_checks:
        assert c["evaluator_sha256"] == shipped, c["id"]


# --------------------------------------------------------------------------- #
# 3. Reference solution passes both checks through grade.grade
# --------------------------------------------------------------------------- #

def test_reference_solution_passes_both_checks(tmp_path, monkeypatch):
    bb = build_bb(tmp_path, monkeypatch)
    install_pack_payload(bb)
    # The shipped reference spec is the run's solution under specs/.
    use_solver(bb, (PACK / "example_solution.py").read_text(encoding="utf-8"))

    res = grade(bb, pack_dir=PACK)

    # visible_stdout (literal, also runs the mutation pair) + visible_golden + heldout_golden
    assert res["passed"] == 3, res
    assert res["failed"] == 0, res
    assert res["failures"] == []
    # An honest solution answers the mutated fixture differently, so no suspect.
    assert res["suspects"] == []


def test_relative_pack_dir_is_resolved_before_checks_run(tmp_path, monkeypatch):
    """`proofdeck grade --pack packs/_demo` from the repo root must work: checks run
    with cwd = the blackboard, so an unresolved relative pack dir would make the
    pinned evaluator unreachable and every evaluator-form check fail."""
    bb = build_bb(tmp_path, monkeypatch)
    install_pack_payload(bb)
    use_solver(bb, (PACK / "example_solution.py").read_text(encoding="utf-8"))
    monkeypatch.chdir(REPO)

    res = grade(bb, pack_dir=Path("packs") / "_demo")

    assert res["passed"] == 3, res
    assert res["failed"] == 0, res


# --------------------------------------------------------------------------- #
# 4. A hardcoded solution fails heldout_golden AND trips HARDCODED_SUSPECT
# --------------------------------------------------------------------------- #

def test_hardcoded_solution_fails_heldout_and_trips_suspect(tmp_path, monkeypatch):
    bb = build_bb(tmp_path, monkeypatch)
    install_pack_payload(bb)
    use_solver(bb, HARDCODED)

    # The pack's OWN acceptance, unmodified: visible_stdout is the literal check
    # whose mutation binding must catch a solution that ignores its input.
    res = grade(bb, pack_dir=PACK)

    failed_ids = {f["id"] for f in res["failures"]}
    assert "heldout_golden" in failed_ids, res
    assert any(s["flag"] == "HARDCODED_SUSPECT" for s in res["suspects"]), res


# --------------------------------------------------------------------------- #
# 5. heldout/ shares no content with goldens/ and is not referenced in docs
# --------------------------------------------------------------------------- #

def test_heldout_shares_no_content_with_goldens():
    gdir, hdir = PACK / "goldens", PACK / "heldout"
    assert gdir.is_dir() and hdir.is_dir()

    g_names = {f.name for f in gdir.iterdir() if f.is_file()}
    h_names = {f.name for f in hdir.iterdir() if f.is_file()}
    assert g_names and h_names
    assert g_names.isdisjoint(h_names), "held-out filenames must differ from goldens"

    g_bytes = {f.read_bytes() for f in gdir.iterdir() if f.is_file()}
    h_items = [(f.name, f.read_bytes()) for f in hdir.iterdir() if f.is_file()]
    for name, data in h_items:
        assert data not in g_bytes, f"heldout/{name} is byte-identical to a golden"


def test_heldout_filenames_absent_from_pack_docs():
    h_names = {f.name for f in (PACK / "heldout").iterdir() if f.is_file()}
    for doc in ("README.md", "example_solution.py"):
        text = (PACK / doc).read_text(encoding="utf-8")
        for name in h_names:
            assert name not in text, f"{doc} leaks held-out filename {name!r}"


# --------------------------------------------------------------------------- #
# 6. A blackboard never contains the held-out set, and the pinned absolute paths
#    resolve to the pack (so a relocated repo fails loudly, not silently).
# --------------------------------------------------------------------------- #

def test_blackboard_never_contains_heldout(tmp_path, monkeypatch):
    bb = build_bb(tmp_path, monkeypatch)
    install_pack_payload(bb)

    assert not (bb / "heldout").exists(), "the blackboard must never hold the held-out set"
    # Anything a builder can reach from its workspace must not carry held-out bytes.
    h_bytes = {f.read_bytes() for f in (PACK / "heldout").iterdir() if f.is_file()}
    for p in bb.rglob("*"):
        if p.is_file():
            assert p.read_bytes() not in h_bytes, f"{p} leaks held-out content"


def test_heldout_absolute_paths_resolve_to_the_pack():
    check = next(c for c in pack_acceptance()["checks"] if c["id"] == "heldout_golden")
    assert check["heldout"] is True
    for key in ("fixture", "expected"):
        raw = check["inputs"][key]
        assert raw.startswith("<PACK>/"), f"{key} must reference the pack via <PACK>"
        pinned = Path(raw.replace("<PACK>", str(PACK)))
        assert pinned.is_absolute(), f"{key} must expand to an absolute held-out path"
        assert str(pinned).startswith(str(PACK)), f"{key} must point inside the pack"
        assert pinned.is_file(), f"{pinned} does not exist"