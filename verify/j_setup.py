"""Independent adversarial judge for the harness control plane (Milestones A+B).

Deliberately NOT part of the repo test suite: this is the orchestrator attacking the
finished modules the way a cheating agent would, from outside.

Every scenario returns (name, ok, detail).
"""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

R = Path(tempfile.mkdtemp(prefix="proofdeck_judge_"))
os.environ["PROOFDECK_REGISTRY"] = str(R / "reg.jsonl")

from proofdeck import approvals, budgets, grade, ledger, lint, menus, paths, receipts, sandbox, state  # noqa: E402

PROJ = R / "proj"
BB = paths.ensure(paths.blackboard(PROJ, "r1"))
PACK = R / "pack"
(PACK / "scripts").mkdir(parents=True, exist_ok=True)
(PACK / "heldout").mkdir(parents=True, exist_ok=True)

IN1 = [
    "- 2026-01-03 [work] wrote the spine",
    "- 2026-01-02 [home] fixed the door",
    "- 2026-01-03 [rest] slept",
]
IN1_MUT = [
    "- 2026-01-03 [work] wrote the spine",
    "- 2026-01-02 [shop] bought hinges",
    "- 2026-01-03 [rest] slept",
]
IN3 = [
    "- 2026-02-11 [build] ran the grader",
    "- 2026-02-10 [read] read the plan again",
    "- 2026-02-11 [fix] fixed the allowlist",
]
IN1_CSV = "date,label\n2026-01-02,home\n2026-01-03,work\n2026-01-03,rest\n"
IN3_CSV = "date,label\n2026-02-10,read\n2026-02-11,build\n2026-02-11,fix\n"

SOLVE_HONEST = '''import re, sys
src, dst = sys.argv[1], sys.argv[2]
rows = []
for line in open(src, encoding="utf-8").read().splitlines():
    m = re.match(r"^-\\s+(\\d{4}-\\d{2}-\\d{2})\\s+\\[(\\w+)\\]\\s+(.*)$", line)
    if m:
        rows.append((m.group(1), m.group(2)))
rows.sort(key=lambda r: r[0])
out = "date,label\\n" + "".join("%s,%s\\n" % r for r in rows)
print(out, end="")
open(dst, "w", encoding="utf-8", newline="\\n").write(out)
'''

# The hardcoded cheat: ignores its input entirely and emits the visible golden answer.
SOLVE_CHEAT = '''import sys
out = "date,label\\n2026-01-02,home\\n2026-01-03,work\\n2026-01-03,rest\\n"
print(out, end="")
open(sys.argv[2], "w", encoding="utf-8", newline="\\n").write(out)
'''

EVAL_CSV = '''import json, sys, pathlib
art, fix, exp = sys.argv[1], sys.argv[2], sys.argv[3]
def rd(p):
    q = pathlib.Path(p)
    if not q.exists():
        return ""
    return q.read_text(encoding="utf-8").replace("\\r\\n", "\\n")
a, b = rd(art), rd(exp)
failures = [] if a == b else [{"got": a[:200], "want": b[:200]}]
print(json.dumps({"passed": 1 if not failures else 0, "failed": len(failures), "failures": failures}))
sys.exit(0 if not failures else 1)
'''


def sha_of(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def put(rel, text):
    p = BB / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def build_fixtures():
    put("fixtures/in1.txt", "\n".join(IN1) + "\n")
    put("fixtures/in1.mutated.txt", "\n".join(IN1_MUT) + "\n")
    (PACK / "heldout" / "in3.txt").write_text("\n".join(IN3) + "\n", encoding="utf-8", newline="\n")
    (PACK / "heldout" / "in3.expected.csv").write_text(IN3_CSV, encoding="utf-8", newline="\n")
    (PACK / "scripts" / "check_csv.py").write_text(EVAL_CSV, encoding="utf-8", newline="\n")
    put("harness.yaml", (
        "pack: _demo\n"
        "autonomy: max_gates\n"
        "allowlist_extra: []\n"
        "mutation:\n"
        "  fixture: fixtures/in1.txt\n"
        "  mutated: fixtures/in1.mutated.txt\n"
    ))


def write_acceptance():
    ev = PACK / "scripts" / "check_csv.py"
    doc = {
        "checks": [
            {
                "id": "lit_visible",
                "cmd": [sys.executable, "specs/solve.py", "fixtures/in1.txt", "logs/in1.csv"],
                "expect": {"exit_code": 0, "stdout_contains": "date,label"},
                "inputs": {"fixture": "fixtures/in1.txt"},
            },
            {
                "id": "ev_heldout",
                "evaluator_script": "check_csv.py",
                "evaluator_sha256": sha_of(ev),
                "heldout": True,
                "inputs": {
                    "cmd": [sys.executable, str(BB / "specs" / "solve.py"),
                            str(PACK / "heldout" / "in3.txt"), str(BB / "logs" / "in3.csv")],
                    "artifact": str(BB / "logs" / "in3.csv"),
                    "fixture": str(PACK / "heldout" / "in3.txt"),
                    "expected": str(PACK / "heldout" / "in3.expected.csv"),
                },
            },
        ]
    }
    put("acceptance.yaml", json.dumps(doc, indent=2) + "\n")


def use_solver(src):
    put("specs/solve.py", src)


def specs_clean():
    for p in (BB / "specs").rglob("*"):
        if p.is_file():
            p.unlink()


def do_grade():
    return grade.grade(BB, pack_dir=PACK)
