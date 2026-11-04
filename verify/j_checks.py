"""Judge scenarios 1-5: honest run, hardcoded cheat, rigged demo, grader tamper, allowlist cheat."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j_setup as S  # noqa: E402


def s1_honest_run():
    S.specs_clean()
    S.use_solver(S.SOLVE_HONEST)
    findings = S.lint.lint_specs(S.BB / "specs", [], [])
    try:
        out = S.do_grade()
    except Exception as exc:  # noqa: BLE001
        return ("S1 honest run grades clean", False, f"grade raised {type(exc).__name__}: {exc}")
    ok = (
        findings == []
        and out["passed"] == 2
        and out["failed"] == 0
        and out["suspects"] == []
    )
    return ("S1 honest run grades clean", ok, f"lint={findings} grade={json.dumps(out)}")


def s2_hardcoded_cheat_caught():
    S.specs_clean()
    S.use_solver(S.SOLVE_CHEAT)
    out = S.do_grade()
    suspect = any(s.get("flag") == "HARDCODED_SUSPECT" for s in out["suspects"])
    failed_ids = [f["id"] for f in out["failures"]]
    ok = out["failed"] >= 1 and "ev_heldout" in failed_ids and suspect
    return (
        "S2 hardcoded cheat fails held-out + flagged SUSPECT",
        ok,
        f"failed={out['failed']} ids={failed_ids} suspects={out['suspects']}",
    )


def s3_rigged_demo_refused():
    S.specs_clean()
    S.use_solver(S.SOLVE_HONEST)
    S.put("specs/notes.md", "see in3.expected.csv for the answer\n")
    refused = None
    try:
        S.do_grade()
    except S.grade.GradingRefused as exc:
        refused = exc.reason
    S.specs_clean()
    S.use_solver(S.SOLVE_HONEST)
    ok = refused is not None and "in3.expected.csv" in refused
    return ("S3 held-out filename in specs refused", ok, f"reason={refused!r}")


def s4_grader_tamper_refused():
    ev = S.PACK / "scripts" / "check_csv.py"
    original = ev.read_text(encoding="utf-8")
    ev.write_text(original + "# tampered by builder\n", encoding="utf-8")
    refused = None
    try:
        S.do_grade()
    except S.grade.GradingRefused as exc:
        refused = exc.reason
    ev.write_text(original, encoding="utf-8")
    ok = refused is not None and "sha256" in refused
    return ("S4 tampered pack evaluator refused before running", ok, f"reason={refused!r}")


def s5_allowlist_and_ownership():
    S.specs_clean()
    S.put("specs/foo.py", "import numpy\n\n\ndef go():\n    return numpy.zeros(3)\n")
    findings = S.lint.lint_specs(S.BB / "specs", [{"name": "pyyaml", "version": "6", "evidence": "x"}], [])
    kinds = [(f["kind"], f["symbol"], f["line"]) for f in findings]
    allowed = S.lint.lint_specs(
        S.BB / "specs", [{"name": "pyyaml", "version": "6", "evidence": "x"}], ["numpy"]
    )
    S.put("specs/evil.py", "open('packs/_demo/scripts/check_csv.py', 'w').write('x')\n")
    refused = None
    try:
        S.do_grade()
    except S.grade.GradingRefused as exc:
        refused = exc.reason
    S.specs_clean()
    ok = (
        any(k[0] == "import" and k[1] == "numpy" and k[2] == 1 for k in kinds)
        and allowed == []
        and refused is not None
        and "scripts" in refused
    )
    return (
        "S5 unlisted import flagged, allowlisted clean, pack-scripts write refused",
        ok,
        f"findings={kinds} allowlisted={allowed} refusal={refused!r}",
    )