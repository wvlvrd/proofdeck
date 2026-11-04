"""Judge scenarios 6-11: budgets stop, receipt honesty, cross-process lock, state lifecycle,
sandbox, operator gates."""

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j_setup as S  # noqa: E402

PY = sys.executable


def s6_budgets_stop():
    st = S.state.new_state("r1", S.PROJ, "_demo")
    verdicts = []
    cur = st
    for _ in range(4):
        cur, verdict, reason = S.budgets.record_retry(cur, "solver")
        verdicts.append((verdict, reason))
    first_three_ok = all(v == "OK" for v, _ in verdicts[:3])
    fourth_halts = verdicts[3][0] == "HALT" and "solver" in (verdicts[3][1] or "")
    y = st
    for _ in range(4):
        y, yv, yr = S.budgets.record_yield(y)
    verdict, _ = S.budgets.check_budgets(st)
    tokens = S.budgets.advisory_token_totals(S.BB)
    ok = (
        first_three_ok
        and fourth_halts
        and yv == "HALT"
        and verdict == "OK"
        and tokens["input_tokens"] == 0
        and st["retry_counts"] == {}
    )
    return (
        "S6 4th retry/yield halts, metrics absence is not a halt, no input mutation",
        ok,
        f"verdicts={verdicts} yields={yv} check={verdict} tokens={tokens} input_state={st['retry_counts']}",
    )


def s7_receipt_names_claim():
    led = S.ledger.new_ledger()
    S.ledger.add_claim(led, "C7", "the tail of metrics.jsonl reports real token counts",
                       "SOURCED", "https://example.invalid/note")
    S.ledger.add_claim(led, "C9", "date,label sorting is stable", "RUN", "runs/1.json")
    artifact = S.BB / "logs" / "in1.csv"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(S.IN1_CSV, encoding="utf-8", newline="\n")
    (S.BB / "logs" / "in1.chain.json").write_text(json.dumps(["C9", "C7"]), encoding="utf-8")
    text = S.receipts.build_receipt(S.BB, "logs/in1.csv", led)
    menu_ok = any(o.get("id") == S.menus.STOP_ID for o in S.menus.DEFAULT_MENU)
    ok = (
        "C7" in text
        and "the tail of metrics.jsonl reports real token counts" in text
        and "SOURCED" in text
        and "in1.csv" in text
        and "\u2192" in text
        # C9 is the PROVEN claim in the chain; the culprit bullet must be C7 only.
        and "- `C7`" in text
        and "- `C9`" not in text
        and "Stop and keep what works" in text
        and menu_ok
    )
    return ("S7 receipt names the exact unproven claim + offers a menu", ok, text.replace("\n", " | "))


def s8_lock_across_processes():
    bb = S.paths.ensure(S.R / "lockproj" / ".proofdeck" / "runs" / "r1")
    code = (
        "import sys, time; sys.path.insert(0, r'%s');"
        "from proofdeck import state; state.acquire_lock(r'%s');"
        "print('HELD', flush=True); time.sleep(8)" % (S.REPO, bb)
    )
    holder = subprocess.Popen([PY, "-c", code], stdout=subprocess.PIPE, text=True)
    line = holder.stdout.readline().strip()
    blocked = None
    try:
        S.state.acquire_lock(bb)
    except S.state.RunLocked as exc:
        blocked = str(exc)
    live = S.state.is_lock_live(bb)
    holder.kill()
    holder.wait()
    S.state.release_lock(bb)
    S.state.acquire_lock(bb)
    S.state.release_lock(bb)
    crashed = bb / ".lock"
    crashed.write_text(json.dumps({"pid": 999999, "created": S.state.now_iso(),
                                   "heartbeat": S.state.now_iso()}), encoding="utf-8")
    reclaimed = None
    try:
        S.state.acquire_lock(bb)
        reclaimed = "reclaimed"
    except S.state.RunLocked as exc:
        reclaimed = f"STILL LOCKED: {exc}"
    S.state.release_lock(bb)
    ok = line == "HELD" and blocked is not None and live and reclaimed == "reclaimed"
    return (
        "S8 live lock blocks a second runner; dead-pid lock is reclaimed",
        ok,
        f"holder={line!r} blocked={blocked!r} live={live} deadpid={reclaimed}",
    )


def s9_state_lifecycle():
    bb = S.paths.ensure(S.R / "life" / ".proofdeck" / "runs" / "r2")
    S.state.acquire_lock(bb)
    st = S.state.new_state("r2", S.R / "life", "_demo")
    st = S.state.save_state(bb, st)
    hb1 = S.state.read_lock(bb)["heartbeat"]
    time.sleep(1.2)
    (bb / "mirror.md").write_text("# Mirror\n\nturn the log into a CSV\n", encoding="utf-8")
    st = S.approvals.approve(bb, st, "mirror")  # the operator signs off first
    st = S.state.advance(bb, st, "verdict")
    hb2 = S.state.read_lock(bb)["heartbeat"]
    loaded = S.state.load_state(bb)
    bad = None
    try:
        S.state.advance(bb, loaded, "nonsense")
    except ValueError as exc:
        bad = str(exc)
    archives = S.paths.register_run("r2", S.R / "life", "_demo")
    S.state.release_lock(bb)
    reg = S.paths.read_registry()
    ok = (
        loaded["stage"] == "verdict"
        and loaded["status"] == "active"
        and hb2 > hb1
        and bad is not None
        and len(reg) >= 1
        and reg[-1]["run_id"] == "r2"
        and archives is None
    )
    return (
        "S9 atomic save, heartbeat refresh, stage advance, registry append",
        ok,
        f"stage={loaded['stage']} hb_moved={hb2 > hb1} bad_stage={bool(bad)} registry={reg[-1] if reg else None}",
    )


def s10_sandbox_hardening():
    tmp = S.R / "sbx"
    tmp.mkdir(exist_ok=True)
    ok_run = S.sandbox.run_command([PY, "-c", "print('ok')"], cwd=tmp)
    redir = S.sandbox.run_command([PY, "-c", "print('marker')", ">", "redirect_me.txt"], cwd=tmp)
    nonzero = S.sandbox.run_command([PY, "-c", "import sys; sys.exit(3)"], cwd=tmp)
    slow = S.sandbox.run_command([PY, "-c", "import time; time.sleep(30)"], cwd=tmp, timeout_s=1,
                                 artifact_dir=tmp / "runs", index=7)
    wrote = (tmp / "runs" / "7.json")
    fields = set(json.loads(wrote.read_text(encoding="utf-8"))) if wrote.exists() else set()
    ok = (
        ok_run["exit_code"] == 0
        and "ok" in ok_run["stdout"]
        and not (tmp / "redirect_me.txt").exists()
        and nonzero["exit_code"] == 3
        and slow["timed_out"] is True
        and slow["exit_code"] == -1
        and fields == {"cmd", "cwd", "exit_code", "timed_out", "stdout", "stderr", "duration_s"}
    )
    return (
        "S10 sandbox: no shell interpretation, timeout kills, artifact shape exact",
        ok,
        f"redir_created={(tmp / 'redirect_me.txt').exists()} nonzero={nonzero['exit_code']} "
        f"timeout={slow['timed_out']}/{slow['duration_s']:.1f}s fields={sorted(fields)}",
    )


def s11_operator_gates():
    """An agent that skips, forges or rewrites the operator's sign-off is stopped.

    Attacks, in order: research before any Mirror; approving the blank template;
    rewriting the Mirror after approval; forging an approval in state.json; grading
    through the real CLI with no Verdict picked. Stopping must still always work.
    """
    proj = S.R / "gates"
    bb = S.paths.ensure(S.paths.blackboard(proj, "g1"))
    st = S.state.save_state(bb, S.state.new_state("g1", proj, "_demo"))
    S.paths.register_run("g1", proj, "_demo")

    def refused(fn):
        try:
            fn()
        except (S.approvals.ApprovalMissing, ValueError) as exc:
            return str(exc)
        return None

    skip = refused(lambda: S.state.advance(bb, st, "research"))
    (bb / "mirror.md").write_bytes((S.REPO / "templates" / "mirror.md").read_bytes())
    blank = refused(lambda: S.approvals.approve(bb, st, "mirror"))

    (bb / "mirror.md").write_text("# Mirror\n\nturn the log into a CSV\n", encoding="utf-8")
    st = S.approvals.approve(bb, st, "mirror")
    (bb / "mirror.md").write_text(
        "# Mirror\n\nturn the log into a CSV, then upload it somewhere\n", encoding="utf-8")
    rewrite = refused(lambda: S.state.advance(bb, st, "research"))

    forged = dict(st)
    forged["approvals"] = dict(st["approvals"])
    forged["approvals"]["mirror"] = {"sha256": "0" * 64, "approved_at": S.state.now_iso()}
    forged["approvals"]["verdict"] = {"sha256": "0" * 64, "approved_at": S.state.now_iso(),
                                      "option": 1, "read": "PROVEN"}
    (bb / "verdict.md").write_text(
        "# Verdict\n\n## Honest read\n\nPROVEN\n\n## Options\n\n1. build\n", encoding="utf-8")
    S.state.save_state(bb, forged)
    forge = refused(lambda: S.state.advance(bb, S.state.load_state(bb), "build"))

    cli = subprocess.run(
        [PY, "-m", "proofdeck", "grade", "--project", str(proj), "--run", "g1"],
        capture_output=True, text=True, cwd=str(S.REPO),
    )
    nothing_ran = not any((bb / "logs").iterdir())

    stop = S.state.advance(bb, S.state.load_state(bb), "done", status="halted")
    ok = (
        skip is not None and "Mirror" in skip
        and blank is not None and "blank template" in blank
        and rewrite is not None and "changed after you approved it" in rewrite
        and forge is not None
        and cli.returncode == 2 and "refused" in cli.stderr and nothing_ran
        and stop["stage"] == "done"
    )
    return (
        "S11 operator gates: no skipping, forging or rewriting the Mirror/Verdict",
        ok,
        f"skip={bool(skip)} blank={bool(blank)} rewrite={bool(rewrite)} forge={bool(forge)} "
        f"cli_grade_rc={cli.returncode} nothing_ran={nothing_ran} stop={stop['stage']}",
    )
