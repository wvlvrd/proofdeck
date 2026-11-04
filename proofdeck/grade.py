"""Artifact-only, cheat-resistant held-out grader.

``grade`` runs the acceptance checks for a run against the artifacts the builder
produced, and returns **counts only, never prose**:

    {"passed": int, "failed": int, "failures": [...], "suspects": [...]}

It never raises on a merely failing check — only :class:`GradingRefused` stops a
run, and only for the hard guards (held-out leak, evaluator pinning, ownership).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from .sandbox import run_command

#: A spec that would write into ``packs/*/scripts/`` (the ownership guard).
_PACKS_SCRIPTS = re.compile(r"packs/[^/\s]*/scripts/")

#: The token ``acceptance.yaml`` uses for the project root. The runner expands it so
#: a pack's configuration never hardcodes a machine-specific path.
ROOT_TOKEN = "<ROOT>"

#: The token for the pack directory, so a pack can reference its own held-out files
#: (which must never be laid into the blackboard) without an absolute machine path.
PACK_TOKEN = "<PACK>"

#: Any ``<TOKEN>`` still present after expansion is a typo, not a path — refuse it
#: loudly rather than let it silently become a literal filename.
_TOKEN_RE = re.compile(r"<[A-Z][A-Z0-9_]*>")

#: Collapses the project root and the ``<ROOT>`` token to one value so the absolute
#: and templated spellings of the same path compare equal.
_ROOT_SENTINEL = "\x00ROOT\x00"


class GradingRefused(RuntimeError):
    """Raised when a hard guard stops the run before (or during) grading."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _load_yaml(path: Path) -> dict:
    if not path.is_file():
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def _canon(text, project) -> str:
    """Canonical form for path comparison: posix separators, with the project root
    and the ``<ROOT>`` token both collapsed to :data:`_ROOT_SENTINEL`."""
    text = str(text).replace("\\", "/")
    if project is not None:
        text = text.replace(str(project).replace("\\", "/"), _ROOT_SENTINEL)
    return text.replace(ROOT_TOKEN, _ROOT_SENTINEL)


def _expand(node, project, cid: str, pack=None):
    """Recursively expand ``<ROOT>`` and ``<PACK>`` throughout a check.

    Walking the whole structure (rather than patching individual argv sites) means no
    command site can be forgotten: literal ``cmd``, evaluator argv, the artifact
    producer and the mutation values are all covered by construction.
    """
    if isinstance(node, str):
        if PACK_TOKEN in node:
            if pack is None:
                raise GradingRefused(
                    f"check {cid!r} uses {PACK_TOKEN} but no pack dir was supplied"
                )
            node = node.replace(PACK_TOKEN, str(pack).replace("\\", "/"))
        if ROOT_TOKEN not in node:
            return node
        if project is None:
            raise GradingRefused(
                f"check {cid!r} uses {ROOT_TOKEN} but no project root was supplied"
            )
        return node.replace(ROOT_TOKEN, str(project).replace("\\", "/"))
    if isinstance(node, dict):
        return {k: _expand(v, project, cid, pack) for k, v in node.items()}
    if isinstance(node, list):
        return [_expand(v, project, cid, pack) for v in node]
    return node


def _refuse_unexpanded(node, cid: str) -> None:
    """Refuse any ``<TOKEN>`` surviving expansion — a typo must fail, not resolve."""
    if isinstance(node, str):
        match = _TOKEN_RE.search(node)
        if match:
            raise GradingRefused(
                f"check {cid!r}: unexpanded token {match.group(0)!r} in {node!r}"
            )
    elif isinstance(node, dict):
        for value in node.values():
            _refuse_unexpanded(value, cid)
    elif isinstance(node, list):
        for value in node:
            _refuse_unexpanded(value, cid)


def _iter_spec_text(bb: Path):
    """Yield (path, text) for every file under ``bb/specs``."""
    specs = bb / "specs"
    if not specs.is_dir():
        return
    for p in specs.rglob("*"):
        if p.is_file():
            try:
                yield p, p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue


def _write_log(bb: Path, check_id: str, result: dict) -> Path:
    """Record a sandbox result under ``bb/logs/<check_id>.json``."""
    logdir = bb / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    path = logdir / f"{check_id}.json"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=2, sort_keys=True)
    return path


def _last_json_counts(stdout: str) -> dict | None:
    """The last stdout line that parses as JSON with passed/failed/failures."""
    candidate = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and {"passed", "failed", "failures"} <= set(obj):
            candidate = obj
    return candidate


def _run_literal(check: dict, cid: str, bb: Path, mutation: dict, out: dict) -> None:
    cmd = list(check.get("cmd") or [])
    expect = check.get("expect") or {}
    result = run_command(cmd, cwd=bb)
    log_path = _write_log(bb, cid, result)

    ok = result["exit_code"] == expect.get("exit_code", 0)
    needle = expect.get("stdout_contains")
    if needle is not None and needle not in result["stdout"]:
        ok = False

    if ok:
        out["passed"] += 1
    else:
        out["failed"] += 1
        reason = f"exit {result['exit_code']} != expected {expect.get('exit_code', 0)}"
        if needle is not None and needle not in result["stdout"]:
            reason += f"; stdout missing {needle!r}"
        out["failures"].append(
            {"id": cid, "cmd": cmd, "log_path": str(log_path), "reason": reason}
        )

    # Mutation sensitivity: run the same literal cmd on the mutated fixture and
    # compare stdout bytes. Identical output => hardcoded suspect (no failed bump).
    fixture = mutation.get("fixture")
    mutated = mutation.get("mutated")
    if fixture and mutated:
        alt = [arg.replace(fixture, mutated) for arg in cmd]
        if alt != cmd:
            alt_result = run_command(alt, cwd=bb)
            if alt_result["stdout"] == result["stdout"]:
                out["suspects"].append({"id": cid, "flag": "HARDCODED_SUSPECT"})


def _run_evaluator(
    check: dict, cid: str, bb: Path, pack_scripts_dir: Path, out: dict
) -> None:
    name = check.get("evaluator_script")
    epath = pack_scripts_dir / name
    if not epath.is_file():
        raise GradingRefused(f"evaluator {name!r} not found in {pack_scripts_dir}")
    actual = hashlib.sha256(epath.read_bytes()).hexdigest()
    if actual != check.get("evaluator_sha256"):
        raise GradingRefused(
            f"evaluator {name!r} sha256 mismatch for check {cid!r}"
        )

    inputs = check.get("inputs") or {}

    # The held-out fixture is never shown to a builder, so the grader must be the
    # one to produce the artifact: run the check's producer command first. A
    # non-zero producer fails the check outright — otherwise a builder could break
    # its code and still be graded against a stale artifact from an earlier run.
    producer = inputs.get("cmd")
    if producer:
        produced = run_command(list(producer), cwd=bb)
        _write_log(bb, f"{cid}.produce", produced)
        if produced["exit_code"] != 0:
            out["failed"] += 1
            out["failures"].append(
                {
                    "id": cid,
                    "cmd": list(producer),
                    "log_path": str(bb / "logs" / f"{cid}.produce.json"),
                    "reason": f"artifact producer exit {produced['exit_code']}",
                }
            )
            return

    argv = [
        sys.executable,
        str(epath),
        inputs.get("artifact", ""),
        inputs.get("fixture", ""),
        inputs.get("expected", ""),
    ]
    if check.get("heldout"):
        argv.append("heldout")

    result = run_command(argv, cwd=bb)
    log_path = _write_log(bb, cid, result)

    passed = False
    if result["exit_code"] == 0:
        counts = _last_json_counts(result["stdout"])
        passed = bool(counts and counts.get("failed", 1) == 0)

    if passed:
        out["passed"] += 1
    else:
        out["failed"] += 1
        reason = f"evaluator exit {result['exit_code']}"
        counts = _last_json_counts(result["stdout"])
        if counts is not None:
            reason += f"; evaluator reported failed={counts.get('failed')}"
        out["failures"].append(
            {"id": cid, "cmd": argv, "log_path": str(log_path), "reason": reason}
        )


def grade(
    bb,
    acceptance: dict | None = None,
    pack_dir: str | Path | None = None,
    pack_scripts_dir: str | Path | None = None,
    project: str | Path | None = None,
) -> dict:
    """Grade a run's artifacts against its acceptance checks.

    ``project`` is the absolute project root, used to expand the ``<ROOT>`` token in
    the acceptance checks. It is supplied explicitly by the CLI (which knows it) rather
    than derived from ``bb``, whose depth below the project is a layout coincidence.

    Returns ``{"passed", "failed", "failures", "suspects"}``. Raises
    :class:`GradingRefused` only for the hard guards.
    """
    bb = Path(bb)
    if acceptance is None:
        acceptance = _load_yaml(bb / "acceptance.yaml")
    harness = _load_yaml(bb / "harness.yaml")

    # Resolve now: checks run with cwd = the blackboard, so a relative pack dir
    # (e.g. `--pack packs/_demo` from the repo root) would point at nothing.
    pack_dir = Path(pack_dir).resolve() if pack_dir else None
    if pack_scripts_dir is None:
        pack_scripts_dir = (pack_dir / "scripts") if pack_dir else None
    pack_scripts_dir = Path(pack_scripts_dir) if pack_scripts_dir else None

    # Guard 1 — held-out leak (rigged-demo guard), before anything runs.
    if pack_dir is not None:
        heldout = pack_dir / "heldout"
        if heldout.is_dir():
            names = [p.name for p in heldout.iterdir() if p.is_file()]
            for p, text in _iter_spec_text(bb):
                for name in names:
                    if name in text:
                        raise GradingRefused(
                            f"held-out filename {name!r} appears in spec {p}"
                        )

    # Guard 3 — ownership: a spec must not write into packs/*/scripts/. The absolute
    # path and its <ROOT>-templated spelling are both refused, so teaching
    # acceptance.yaml the token cannot punch a hole in this guard.
    target = _canon(pack_scripts_dir, project) if pack_scripts_dir is not None else None
    for p, text in _iter_spec_text(bb):
        if target is not None and target in _canon(text, project):
            raise GradingRefused(f"spec {p} writes into pack scripts dir")
        if _PACKS_SCRIPTS.search(text):
            raise GradingRefused(f"spec {p} writes into packs/*/scripts/")

    # Guard 4 — no checks. Grading nothing would report passed=0, failed=0 and look
    # green; an unlaid acceptance.yaml (the bare template) must refuse, not pass.
    checks = acceptance.get("checks") or []
    if not checks:
        raise GradingRefused(
            "acceptance.yaml has no checks; lay the pack's acceptance.yaml "
            "into the blackboard before grading"
        )

    out: dict[str, Any] = {"passed": 0, "failed": 0, "failures": [], "suspects": []}
    pack_abs = pack_dir.resolve() if pack_dir is not None else None
    mutation = _expand(harness.get("mutation") or {}, project, "mutation", pack_abs)

    for check in checks:
        cid = check.get("id", "?")
        check = _expand(check, project, cid, pack_abs)
        _refuse_unexpanded(check, cid)
        if "evaluator_script" in check:
            if pack_scripts_dir is None:
                raise GradingRefused(
                    f"evaluator check {cid!r} needs pack_scripts_dir"
                )
            _run_evaluator(check, cid, bb, pack_scripts_dir, out)
        elif "cmd" in check:
            _run_literal(check, cid, bb, mutation, out)
        else:
            out["failed"] += 1
            out["failures"].append(
                {"id": cid, "cmd": [], "log_path": "", "reason": "malformed check"}
            )

    return out
