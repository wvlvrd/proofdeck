"""Command-line entry point for Proofdeck (``proofdeck`` / ``python -m proofdeck``).

Thin dispatcher: parses argv, resolves the run/project, and delegates each
subcommand to the leaf modules — it never reimplements them. Machine-readable
output goes to stdout; errors go to stderr. ``main`` returns an int exit code
that :mod:`proofdeck.__main__` passes to ``sys.exit``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

import yaml

from . import (
    approvals,
    contract,
    grade,
    ledger,
    lint,
    paths,
    receipts,
    sandbox,
    state,
)

#: Directory holding the stock blackboard files copied by ``new``.
TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
_TEMPLATE_FILES = (
    "goal.md",
    "contract.md",
    "claim_ledger.yaml",
    "harness.yaml",
    "acceptance.yaml",
    "mirror.md",
    "verdict.md",
)


# --------------------------------------------------------------------- helpers


def _parse_duration(text: str) -> float:
    """``20m`` / ``90s``; a bare number is minutes."""
    t = text.strip().lower()
    if t.endswith("s"):
        return float(t[:-1]) / 60.0
    if t.endswith("m"):
        return float(t[:-1])
    return float(t)


def _resolve_run(project, run_id) -> Path:
    """Blackboard for ``run_id`` under ``project`` (newest-first fallbacks).

    When ``run_id`` is given but not under ``project``, resolve the project
    from the registry record for that id (tolerating duplicate lines). With no
    ``run_id``, return the newest existing blackboard of ``project``.
    """
    if run_id:
        cand = paths.blackboard(project, run_id)
        if state.state_path(cand).exists():
            return cand
        for rec in reversed(paths.read_registry()):
            if rec.get("run_id") == run_id:
                return paths.blackboard(rec.get("project", project), run_id)
        return cand
    bbs = list(paths.iter_blackboards(project))
    if not bbs:
        raise FileNotFoundError(f"no run found under project {project!r}")
    return bbs[0]


def _next_index(runs_dir) -> int:
    """The next ``<n>.json`` index under ``bb/runs``, starting at 1."""
    if not runs_dir.is_dir():
        return 1
    nums = []
    for p in runs_dir.glob("*.json"):
        try:
            nums.append(int(p.stem))
        except ValueError:
            continue
    return (max(nums) + 1) if nums else 1


# ------------------------------------------------------------------ subcommands


def cmd_new(args) -> int:
    run_id = args.run_id or time.strftime("run-%Y%m%d-%H%M%S")
    bb = paths.ensure(paths.blackboard(args.project, run_id))
    if not TEMPLATES.is_dir():
        raise FileNotFoundError(f"templates dir not found: {TEMPLATES}")
    for name in _TEMPLATE_FILES:
        shutil.copy2(TEMPLATES / name, bb / name)
    if args.brief:
        shutil.copy2(args.brief, bb / "goal.md")
    # Record the chosen pack in the copied manifest.
    try:
        hy = yaml.safe_load((bb / "harness.yaml").read_text(encoding="utf-8")) or {}
        hy["pack"] = args.pack
        (bb / "harness.yaml").write_text(
            yaml.safe_dump(hy, sort_keys=False), encoding="utf-8"
        )
    except (OSError, yaml.YAMLError):
        pass
    st = state.new_state(run_id, args.project, args.pack)
    contract.freeze(bb, st)  # records contract_hash into state.json
    paths.register_run(run_id, args.project, args.pack)
    print(run_id)
    print(bb)
    print("next: " + approvals.next_step(bb, st))
    return 0


def cmd_status(args) -> int:
    bb = _resolve_run(args.project, args.run)
    st = state.load_state(bb)
    lock = state.read_lock(bb)
    if lock is None:
        lock_state = "none"
    elif state.is_lock_live(bb):
        lock_state = "live"
    else:
        lock_state = "stale"
    budgets = st.get("budgets") or {}
    retries = dict(st.get("retry_counts") or {})
    used_retries = max(retries.values()) if retries else 0
    remaining = {
        "max_retries_per_module": max(0, int(budgets.get("max_retries_per_module", 0)) - used_retries),
        "max_yields": max(0, int(budgets.get("max_yields", 0)) - int(st.get("yield_count", 0))),
        "wall_clock_hours": budgets.get("wall_clock_hours", 0),
    }
    print(f"run_id: {st.get('run_id')}")
    print(f"stage: {st.get('stage')}")
    print(f"status: {st.get('status')}")
    print(f"lock: {lock_state}")
    print(f"budget_remaining: {json.dumps(remaining, sort_keys=True)}")
    print("next: " + approvals.next_step(bb, st))
    return 0


def cmd_ledger(args) -> int:
    bb = _resolve_run(args.project, args.run)
    lg = ledger.load_ledger(bb)
    counts: dict[str, int] = {}
    for claim in lg.get("claims", []):
        cid = claim.get("id", "?")
        status = claim.get("status", "?")
        text = claim.get("text", "")
        print(f"{cid}\t{status}\t{text}")
        counts[status] = counts.get(status, 0) + 1
    print("counts: " + json.dumps(counts, sort_keys=True))
    return 0


def cmd_spike(args) -> int:
    bb = paths.ensure(_resolve_run(args.project, args.run))
    if not _gate(bb, approvals.REQUIRED["research"], "run anything"):
        return 2
    state.acquire_lock(bb)  # raises RunLocked on a live lock
    try:
        index = _next_index(bb / "runs")
        result = sandbox.run_command(
            list(args.argv), cwd=bb, artifact_dir=bb / "runs", index=index
        )
    finally:
        state.release_lock(bb)
    print(json.dumps(result))
    return 0


def cmd_lint(args) -> int:
    bb = _resolve_run(args.project, args.run)
    findings = lint.lint_run(bb)
    for f in findings:
        print(f"{f['file']}:{f['line']} {f['kind']} {f['symbol']}")
    return 1 if findings else 0


def cmd_grade(args) -> int:
    bb = _resolve_run(args.project, args.run)
    if not _gate(bb, approvals.REQUIRED["grade"], "grade anything"):
        return 2
    try:
        counts = grade.grade(
            bb, pack_dir=args.pack if args.pack else None, project=args.project
        )
    except grade.GradingRefused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(counts))
    return 1 if counts["failed"] > 0 else 0


def cmd_receipt(args) -> int:
    bb = _resolve_run(args.project, args.run)
    text = receipts.build_receipt(bb, args.artifact, ledger.load_ledger(bb))
    print(text)
    return 0


def _gate(bb, gates, doing: str) -> bool:
    """True when every approval in ``gates`` holds; else explain on stderr."""
    try:
        st = state.load_state(bb)
    except FileNotFoundError:
        print(f"refused: {bb} has no state.json — create runs with `proofdeck new`", file=sys.stderr)
        return False
    try:
        approvals.require(bb, st, gates)
    except approvals.ApprovalMissing as exc:
        print(f"refused: cannot {doing} yet — {exc.reason}.", file=sys.stderr)
        print("next: " + approvals.next_step(bb, st), file=sys.stderr)
        return False
    return True


def _show(args, gate: str) -> int:
    bb = _resolve_run(args.project, args.run)
    st = state.load_state(bb)
    path = approvals.file_path(bb, gate)
    if path.is_file():
        print(path.read_text(encoding="utf-8").rstrip())
    else:
        print(f"({approvals.FILES[gate]} has not been written yet)")
    ok, reason = approvals.check(bb, st, gate)
    print()
    print("approved: yes" if ok else f"approved: no — {reason}")
    print("next: " + approvals.next_step(bb, st))
    return 0


def cmd_mirror(args) -> int:
    return _show(args, approvals.MIRROR)


def cmd_verdict(args) -> int:
    return _show(args, approvals.VERDICT)


def cmd_approve(args) -> int:
    bb = _resolve_run(args.project, args.run)
    try:
        state.acquire_lock(bb)
    except state.RunLocked as exc:
        print(f"cannot approve right now: {exc}", file=sys.stderr)
        return 2
    try:
        st = state.load_state(bb)
        try:
            st = approvals.approve(bb, st, args.gate, option=args.option)
        except ValueError as exc:
            print(f"not approved: {exc}.", file=sys.stderr)
            return 1
    finally:
        state.release_lock(bb)
    rec = st["approvals"][args.gate]
    if args.gate == approvals.MIRROR:
        print("approved the Mirror.")
    else:
        print(f"approved the Verdict: option {rec['option']} — {rec['option_text']}")
    print("next: " + approvals.next_step(bb, st))
    return 0


def cmd_advance(args) -> int:
    bb = _resolve_run(args.project, args.run)
    try:
        state.acquire_lock(bb)
    except state.RunLocked as exc:
        print(f"cannot advance right now: {exc}", file=sys.stderr)
        return 2
    try:
        st = state.load_state(bb)
        try:
            st = state.advance(bb, st, args.to)
        except approvals.ApprovalMissing as exc:
            print(f"refused: cannot move to {args.to} — {exc.reason}.", file=sys.stderr)
            print("next: " + approvals.next_step(bb, st), file=sys.stderr)
            return 2
    finally:
        state.release_lock(bb)
    print(f"stage: {st.get('stage')}")
    print("next: " + approvals.next_step(bb, st))
    return 0


def cmd_close(args) -> int:
    """Retire a finished run: advance it to a terminal stage and status.

    Idempotent, and refuses a live-locked run so closing never clobbers one in
    flight. ``resume`` already skips ``complete``/``done`` runs, so this is the
    subcommand that actually ends a run's life instead of leaving the watchdog
    to reclaim it forever.
    """
    bb = _resolve_run(args.project, args.run)
    st = state.load_state(bb)
    if st.get("stage") == args.stage and st.get("status") == args.status:
        print(f"{st.get('run_id')} already {args.status} at stage {args.stage}")
        return 0
    try:
        state.acquire_lock(bb)
    except state.RunLocked as exc:
        print(f"cannot close {st.get('run_id')}: {exc}", file=sys.stderr)
        return 2
    try:
        st = state.advance(bb, st, args.stage, status=args.status)
    except approvals.ApprovalMissing as exc:
        print(f"cannot close at stage {args.stage}: {exc.reason}", file=sys.stderr)
        return 2
    finally:
        state.release_lock(bb)
    print(f"closed {st.get('run_id')}: {st.get('status')} at stage {st.get('stage')}")
    return 0


def cmd_resume(args) -> int:
    stale = _parse_duration(args.stale)
    for rec in reversed(paths.read_registry()):
        run_id = rec.get("run_id")
        project = rec.get("project")
        if not run_id or not project:
            continue
        bb = paths.blackboard(project, run_id)
        if not state.state_path(bb).exists():
            continue
        st = state.load_state(bb)
        if st.get("status") == "complete" or st.get("stage") == "done":
            continue  # finished — nothing to resume
        if state.read_lock(bb) is not None and not state.lock_is_stale(bb, stale):
            continue  # live lock: reclaiming would clobber a running agent — skip silently
        try:
            state.acquire_lock(bb, stale_after_minutes=stale)
        except state.RunLocked:
            continue
        # The CLI does not perform the resumed work — it hands the run back to its
        # caller (a watchdog tick, or the agent session that will continue it).
        # Holding a lock past the life of the process that took it is precisely the
        # leak stale-lock recovery exists to clean up, so release before returning.
        state.release_lock(bb)
        print(f"resumed {run_id} at stage {st.get('stage')}")
        return 0
    return 0


# ----------------------------------------------------------------------- parser


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="proofdeck")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--project", default=os.getcwd())

    p = sub.add_parser("new")
    common(p)
    p.add_argument("--pack", default="pack")
    p.add_argument("--run-id")
    p.add_argument("--brief")
    p.set_defaults(func=cmd_new)

    fs = sub.add_parser("status")
    common(fs)
    fs.add_argument("--run")
    fs.set_defaults(func=cmd_status)

    fl = sub.add_parser("ledger")
    common(fl)
    fl.add_argument("--run")
    fl.set_defaults(func=cmd_ledger)

    fn = sub.add_parser("lint")
    common(fn)
    fn.add_argument("--run")
    fn.set_defaults(func=cmd_lint)

    fg = sub.add_parser("grade")
    common(fg)
    fg.add_argument("--run")
    fg.add_argument("--pack")
    fg.set_defaults(func=cmd_grade)

    fr = sub.add_parser("receipt")
    common(fr)
    fr.add_argument("--run")
    fr.add_argument("--artifact", required=True)
    fr.set_defaults(func=cmd_receipt)

    fp = sub.add_parser("spike")
    common(fp)
    fp.add_argument("--run")
    fp.add_argument("argv", nargs="+")
    fp.set_defaults(func=cmd_spike)

    fz = sub.add_parser("resume")
    common(fz)
    fz.add_argument("--stale", default="20m")
    fz.set_defaults(func=cmd_resume)

    fm = sub.add_parser("mirror", help="show the Mirror and whether you approved it")
    common(fm)
    fm.add_argument("--run")
    fm.set_defaults(func=cmd_mirror)

    fv = sub.add_parser("verdict", help="show the Verdict and whether you picked an option")
    common(fv)
    fv.add_argument("--run")
    fv.set_defaults(func=cmd_verdict)

    fa = sub.add_parser("approve", help="approve the Mirror, or pick a Verdict option")
    common(fa)
    fa.add_argument("--run")
    fa.add_argument("gate", choices=list(approvals.GATES))
    fa.add_argument("--option", type=int)
    fa.set_defaults(func=cmd_approve)

    fd = sub.add_parser("advance", help="move the run to a stage (gated by approvals)")
    common(fd)
    fd.add_argument("--run")
    fd.add_argument("--to", required=True, choices=list(state.STAGES))
    fd.set_defaults(func=cmd_advance)

    fc = sub.add_parser("close")
    common(fc)
    fc.add_argument("--run")
    fc.add_argument("--stage", default="done", choices=list(state.STAGES))
    fc.add_argument("--status", default="complete", choices=list(state.STATUSES))
    fc.set_defaults(func=cmd_close)

    return parser


def _utf8_streams() -> None:
    """Write UTF-8 everywhere. Operator-facing text (Mirror, Verdict, receipts) uses
    characters like "—" and "→"; on Windows a piped stdout defaults to cp1252 and would
    print garbage or crash on them."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    _utf8_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())