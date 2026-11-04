"""Tests for ``proofdeck.approvals`` — the operator's Mirror and Verdict sign-offs.

These gates are why a non-technical operator can trust a run: nothing is researched
before they confirm the agent understood them (Mirror), and nothing is built or
graded before they pick from an honest set of options (Verdict). Each approval is
bound to the exact text they read.
"""

import json
from pathlib import Path

import pytest
from jsonschema import validate

from proofdeck import approvals, paths, state

REPO = Path(__file__).resolve().parent.parent

MIRROR = "# Mirror\n\n## What I understood you want\n\nA CSV from a log.\n"
VERDICT = (
    "# Verdict\n\n## Honest read\n\nPLAUSIBLE - one source, not yet run.\n\n"
    "## Options\n\n1. **Build it** - cost: an hour.\n"
    "2. **Research more** - cost: a day.\n3. **Stop here and keep what works**\n"
)


@pytest.fixture
def bb(tmp_path, monkeypatch):
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "reg.jsonl"))
    bb = paths.ensure(paths.blackboard(tmp_path / "proj", "r1"))
    state.save_state(bb, state.new_state("r1", tmp_path / "proj", "p"))
    return bb


def _write(bb, name, text):
    (bb / name).write_text(text, encoding="utf-8")


# ------------------------------------------------------------------ parse_verdict


def test_parse_verdict_reads_one_honest_read_and_numbered_options():
    parsed = approvals.parse_verdict(VERDICT)
    assert parsed["read"] == "PLAUSIBLE"
    assert len(parsed["options"]) == 3
    assert parsed["options"][0].startswith("**Build it**")


@pytest.mark.parametrize(
    "text, words",
    [
        ("## Honest read\n\nmaybe?\n\n## Options\n\n1. a\n", "exactly one honest read"),
        ("## Honest read\n\nPROVEN or FANTASY\n\n## Options\n\n1. a\n", "exactly one"),
        ("## Honest read\n\nPROVEN\n\n## Options\n\nno list here\n", "no numbered options"),
        ("## Honest read\n\nPROVEN\n\n## Options\n\n1. a\n2. b\n3. c\n4. d\n", "at most 3"),
    ],
)
def test_parse_verdict_rejects_malformed(text, words):
    with pytest.raises(ValueError, match=words):
        approvals.parse_verdict(text)


# ---------------------------------------------------------------------- the gates


def test_stage_gates_follow_the_operator(bb):
    st = state.load_state(bb)
    # Nothing past the mirror without an approved Mirror...
    with pytest.raises(approvals.ApprovalMissing, match="not written the Mirror"):
        state.advance(bb, st, "research")
    _write(bb, "mirror.md", MIRROR)
    with pytest.raises(approvals.ApprovalMissing, match="not approved the Mirror"):
        state.advance(bb, st, "research")
    st = approvals.approve(bb, st, "mirror")
    st = state.advance(bb, st, "research")
    st = state.advance(bb, st, "verdict")
    # ...and nothing built or graded without a chosen Verdict option.
    for stage in ("build", "grade"):
        with pytest.raises(approvals.ApprovalMissing, match="Verdict"):
            state.advance(bb, st, stage)
    _write(bb, "verdict.md", VERDICT)
    st = approvals.approve(bb, st, "verdict", option=2)
    st = state.advance(bb, st, "build")
    st = state.advance(bb, st, "grade")
    assert st["stage"] == "grade"
    rec = st["approvals"]["verdict"]
    assert rec["option"] == 2 and rec["read"] == "PLAUSIBLE"
    assert rec["option_text"].startswith("Research more - cost")


def test_stopping_never_needs_approval(bb):
    st = state.advance(bb, state.load_state(bb), "done", status="complete")
    assert st["stage"] == "done"


def test_approval_is_bound_to_the_exact_text(bb):
    _write(bb, "mirror.md", MIRROR)
    st = approvals.approve(bb, state.load_state(bb), "mirror")
    assert approvals.check(bb, st, "mirror") == (True, "")
    _write(bb, "mirror.md", MIRROR + "\nAlso delete the old reports.\n")
    ok, reason = approvals.check(bb, st, "mirror")
    assert not ok and "changed after you approved it" in reason
    with pytest.raises(approvals.ApprovalMissing):
        state.advance(bb, st, "research")


def test_verdict_needs_mirror_first_and_a_valid_option(bb):
    st = state.load_state(bb)
    _write(bb, "verdict.md", VERDICT)
    with pytest.raises(ValueError, match="approve the Mirror first"):
        approvals.approve(bb, st, "verdict", option=1)
    _write(bb, "mirror.md", MIRROR)
    st = approvals.approve(bb, st, "mirror")
    for bad in (None, 0, 4):
        with pytest.raises(ValueError, match="from 1 to 3"):
            approvals.approve(bb, st, "verdict", option=bad)
    with pytest.raises(ValueError, match="takes no option"):
        approvals.approve(bb, st, "mirror", option=1)


def test_unfilled_templates_cannot_be_approved(bb):
    for gate, name in approvals.FILES.items():
        (bb / name).write_bytes((REPO / "templates" / name).read_bytes())
    st = state.load_state(bb)
    with pytest.raises(ValueError, match="blank template"):
        approvals.approve(bb, st, "mirror")
    assert "writing the Mirror" in approvals.next_step(bb, st)


def test_templated_verdict_parses_once_filled():
    """The stock template's shape is one the parser accepts (minus the marker)."""
    text = (REPO / "templates" / "verdict.md").read_text(encoding="utf-8")
    text = text.replace("One of PROVEN / PLAUSIBLE / FANTASY", "PROVEN")
    assert len(approvals.parse_verdict(text)["options"]) == 3


def test_demo_pack_mirror_and_verdict_are_approvable(bb):
    pack = REPO / "packs" / "_demo"
    for name in ("mirror.md", "verdict.md"):
        (bb / name).write_bytes((pack / name).read_bytes())
    st = approvals.approve(bb, state.load_state(bb), "mirror")
    st = approvals.approve(bb, st, "verdict", option=1)
    assert st["approvals"]["verdict"]["read"] == "PROVEN"


def test_approved_state_validates_against_schema(bb):
    _write(bb, "mirror.md", MIRROR)
    _write(bb, "verdict.md", VERDICT)
    st = approvals.approve(bb, state.load_state(bb), "mirror")
    approvals.approve(bb, st, "verdict", option=1)
    schema = json.loads((REPO / "schemas" / "run_state.schema.json").read_text("utf-8"))
    validate(state.load_state(bb), schema)


def test_next_step_speaks_plain_language_at_each_point(bb):
    st = state.load_state(bb)
    assert "writing the Mirror" in approvals.next_step(bb, st)
    _write(bb, "mirror.md", MIRROR)
    assert "Waiting on you" in approvals.next_step(bb, st)
    st = approvals.approve(bb, st, "mirror")
    assert "researching" in approvals.next_step(bb, st)
    st = state.advance(bb, st, "verdict")
    assert "come back with a Verdict" in approvals.next_step(bb, st)
    _write(bb, "verdict.md", VERDICT)
    assert "approve verdict --option N" in approvals.next_step(bb, st)
    st = approvals.approve(bb, st, "verdict", option=1)
    assert "You chose option 1" in approvals.next_step(bb, st)
