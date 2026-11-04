# CONTRACT.md — frozen interfaces

> **Reading this as a user or contributor?** This is the build contract Proofdeck was
> written against: parallel coding agents each owned one module and wrote to the exact
> names below, while one orchestrator held the shared files and ran `git`. It is kept
> verbatim because it is both the authoritative public-API reference and a worked
> example of the discipline Proofdeck enforces. The "Agent X" owners and "DO NOT EDIT"
> rules describe that build, not how to contribute — for that, open an issue or PR.

**Frozen at Task 1.** Every module listed here has an owner and an exact public API.
Parallel agents write against these names **verbatim**. If you believe a name is wrong,
stop and report it — do not rename it, and do not edit any file you do not own.

Repo: the repository root · venv: `.venv` · run tests from the repo root with
`.venv/Scripts/python.exe -m pytest tests/test_X.py -v` (POSIX: `.venv/bin/python`)

## Owned by the orchestrator (DO NOT EDIT)

`pyproject.toml`, `.gitignore`, `README.md`, `CONTRACT.md`, `conftest.py`,
`proofdeck/__init__.py`, `proofdeck/paths.py`, `proofdeck/state.py`, `schemas/*`, `templates/*`.

No agent runs `git` — the orchestrator commits. Concurrent `git` in a shared worktree
races on `index.lock`.

## Shared vocabulary

- Claim statuses: `RUN` | `SOURCED` | `ASSUMED` | `DEAD`. `RUN` and `DEAD` **require** `evidence`.
- Stages (ordered): `mirror → research → verdict → build → grade → done`.
- Statuses: `active` | `halted` | `complete`.
- Verdict constants (budgets): `OK = "OK"`, `HALT = "HALT"`.
- Timestamps: ISO-8601 UTC with `Z`, second precision — `proofdeck.state.now_iso()`.
- Blackboard (bb) = `Path` to `<project>/<state dir>/runs/<run_id>/` (state dir =
  `PROOFDECK_STATE_DIR`, default `.proofdeck`), subdirs
  `fixtures specs runs logs receipts`.

### Already implemented (read the source before you write against it)

```python
# proofdeck/paths.py
SUBDIRS: tuple[str, ...]
state_dirname() -> str                        # PROOFDECK_STATE_DIR env, default ".proofdeck"
registry_path() -> Path                       # PROOFDECK_REGISTRY env override
blackboard(project, run_id) -> Path
ensure(bb) -> Path
register_run(run_id, project, pack, created=None) -> None   # one append-only JSONL line
read_registry() -> list[dict]
iter_blackboards(project) -> Iterable[Path]

# proofdeck/state.py
class RunLocked(RuntimeError)
STAGES, STATUSES, STALE_AFTER_MINUTES = 20
FALLBACK_BUDGETS: dict
now_iso() -> str ; parse_iso(s) -> datetime
lock_path(bb) -> Path ; read_lock(bb) -> dict|None
lock_is_stale(bb, stale_after_minutes=20) -> bool     # dead pid OR old heartbeat
acquire_lock(bb, stale_after_minutes=20) -> dict      # raises RunLocked; silent on failure
refresh_heartbeat(bb) -> None ; release_lock(bb) -> bool
is_lock_live(bb, stale_after_minutes=20) -> bool
new_state(run_id, project, pack, autonomy="max_gates", budgets=None, contract_hash="") -> dict
state_path(bb) -> Path ; save_state(bb, state) -> dict   # atomic + heartbeat
load_state(bb) -> dict ; advance(bb, state, stage, status=None) -> dict
    # raises approvals.ApprovalMissing when the target stage's operator gate is closed
set_budget_key(bb, state, key, value) -> dict
```

### `proofdeck/approvals.py` — the operator gates (added after the freeze, v0.1.0)

The Mirror and the Verdict are the operator's two sign-offs, and they are what lets a
non-technical operator trust a run. Both are enforced in code.

```python
MIRROR = "mirror" ; VERDICT = "verdict" ; GATES = (MIRROR, VERDICT)
FILES = {"mirror": "mirror.md", "verdict": "verdict.md"}   # in the blackboard
UNFILLED_MARKER = "<!-- proofdeck:unfilled -->"           # stock templates carry it
READS = ("PROVEN", "PLAUSIBLE", "FANTASY") ; MAX_OPTIONS = 3
REQUIRED = {"mirror": (), "research": (MIRROR,), "verdict": (MIRROR,),
            "build": (MIRROR, VERDICT), "grade": (MIRROR, VERDICT), "done": ()}
class ApprovalMissing(RuntimeError)      # .reason: plain-language str
parse_verdict(text) -> {"read": str, "options": [str]}   # ValueError if malformed
file_path(bb, gate) -> Path
check(bb, state, gate) -> (ok: bool, reason: str)
require(bb, state, gates) -> None ; require_for_stage(bb, state, stage) -> None
approve(bb, state, gate, option=None) -> dict            # records + saves; ValueError
next_step(bb, state) -> str                              # one plain-language sentence
```

Rules, each one a test (`tests/test_approvals.py`, judge S11):

1. **Mirror before anything.** `state.advance` refuses to enter `research` or `verdict`
   without an approved Mirror. The CLI's `spike` refuses too, because nothing runs
   before the operator confirms that the agent understood them.
2. **Verdict before build.** Entering `build` or `grade` also needs an approved Verdict
   that names one option by number. The CLI's `grade` refuses (exit 2) until the
   operator picks one.
3. **Bound to the text.** An approval stores the sha256 of the file the operator read.
   If the file is edited afterwards, the approval stops counting. A forged approval
   whose hash doesn't match is refused the same way.
4. **No blank sign-offs.** A file still carrying `UNFILLED_MARKER` cannot be approved.
5. **Verdict shape.** Exactly one honest read out of `READS` under `## Honest read`,
   and 1..3 numbered options under `## Options`. The Verdict can only be approved
   after the Mirror.
6. **Stopping is always allowed.** `mirror` and `done` need no approval.
7. **Plain language.** Every `reason` and `next_step` is written for the operator, not
   for a developer.

`state.json` gains an optional `approvals` object, which the schema describes:
`{"mirror": {sha256, approved_at}, "verdict": {sha256, approved_at, option, option_text, read}}`.

## Module APIs — one owner each

### `proofdeck/ledger.py` (Agent L)

```python
add_claim(ledger: dict, cid: str, text: str, status: str, evidence: str | None = None,
          created: str | None = None) -> dict   # mutates + returns ledger
set_status(ledger: dict, cid: str, status: str, evidence: str | None = None) -> dict
get_claim(ledger: dict, cid: str) -> dict
buildable(ledger: dict) -> list[dict]            # only RUN claims
require_proven(ledger: dict, ids: list[str]) -> None   # raises UnprovenClaim naming the offenders
load_ledger(bb) -> dict                          # YAML at bb/"claim_ledger.yaml", {"claims": [...]} default
save_ledger(bb, ledger) -> None                  # atomic, same style as state._atomic_write
new_ledger() -> dict                             # {"claims": []}
class UnprovenClaim(RuntimeError)                # .offenders: list[str]
```

Rules: adding a `RUN` or `DEAD` claim without `evidence` raises `ValueError`.
`SOURCED`/`ASSUMED` never require evidence. A claim is never deleted — only downgraded.
`require_proven` raises `UnprovenClaim` whose message contains **every** offending id.

### `proofdeck/budgets.py` (Agent B)

```python
OK = "OK" ; HALT = "HALT"
DEFAULT_BUDGETS = {"max_retries_per_module": 3, "max_yields": 3, "wall_clock_hours": 8}
check_budgets(state: dict, now: str | None = None) -> tuple[str, str | None]   # (OK|HALT, reason)
record_retry(state: dict, module: str) -> tuple[dict, str, str | None]   # (state', verdict, reason)
record_yield(state: dict) -> tuple[dict, str, str | None]
advisory_token_totals(bb) -> dict     # {"input_tokens": n, "output_tokens": n, "records": n}
```

Rules: the counters are the only authority. `DEFAULT_BUDGETS` must equal
`proofdeck.state.FALLBACK_BUDGETS` — assert it in your test; the spine does not import
this module, so the literal is duplicated deliberately.
`record_retry` increments
`retry_counts[module]`, then returns `HALT` when the new count **exceeds**
`max_retries_per_module` (so 3 retries pass, the **4th** halts) — same
increment-then-judge shape for yields, 4th yield halts. Reason strings are non-empty
and name the counter and the limit, e.g.
`"retry budget exhausted for module 'solver': 4 > 3"`.
`check_budgets` halts when wall-clock age exceeds `wall_clock_hours`, or when an
outstanding counter is already over its limit; it must NOT halt on missing
`metrics.jsonl` — token numbers are advisory and come from `advisory_token_totals`,
which returns zeros when the file is absent or unparseable. Neither function mutates
its input state (return a copy).

### `proofdeck/lint.py` (Agent N)

```python
lint_specs(specs_dir: str | Path,
           primitives: list[dict],
           allowlist_extra: list[str] | None = None) -> list[dict]
lint_run(bb) -> list[dict]     # reads bb/"dossier.yaml" + bb/"harness.yaml", lints bb/"specs"
```

A finding is
`{"file": str, "line": int, "symbol": str, "kind": "import"|"call", "message": str}`
with `file` **relative to `specs_dir`** and `line` 1-based. Python files are parsed
with `ast`. Imports of modules not in `primitives` (dossier `primitives:` is a list of
`{name, version, evidence}`) and not in `allowlist_extra` are findings. Calls to
`subprocess.*`/`os.system` whose literal first string argument's basename is not in
`allowlist_extra` are findings. Non-Python specs get a documented regex pass.
Stdlib-only imports are always allowed; a documented `STDLIB_OK` allowlist covers them.
An empty `primitives` list means **nothing** is allowed beyond stdlib.

### `proofdeck/sandbox.py` (Agent S)

```python
run_command(argv: list[str], cwd: str | Path, timeout_s: float = 60.0,
            artifact_dir: str | Path | None = None, index: int = 1,
            env: dict | None = None) -> dict
```

Returns `{"cmd", "cwd", "exit_code", "timed_out", "stdout", "stderr", "duration_s"}`
where `cmd` is the argv list, `timed_out` a bool, `exit_code` an int
(`-1` when timed out/killed), `duration_s` a float. When `artifact_dir` is given the
same dict is written to `<artifact_dir>/<index>.json`. Uses
`subprocess.run(argv, timeout=...)` with **argv lists only — never a shell string,
never `shell=True`**. `env` defaults to `os.environ` copy (never inherits `POLLUTE`).
Always returns a dict; it does not raise on non-zero exit or timeout.

### `proofdeck/grade.py` (Agent G) — the heaviest module

```python
class GradingRefused(RuntimeError)      # .reason: str
grade(bb, acceptance: dict | None = None, pack_dir: str | Path | None = None,
      pack_scripts_dir: str | Path | None = None,
      project: str | Path | None = None) -> dict
```

`grade` loads `acceptance.yaml` and `harness.yaml` from `bb` unless given, and returns
**counts only, never prose**:
`{"passed": int, "failed": int, "failures": [ {...} ], "suspects": [ ... ]}`.
Each failure is `{"id", "cmd", "log_path", "reason"}` and `cmd` is the argv list that failed.

Hard rules, each one a test:

1. **Held-out guard** — raises `GradingRefused` before running anything if any held-out
   filename (basename of each file under the pack's `heldout/`) appears anywhere under
   `bb/"specs"`. This is the rigged-demo guard.
2. **Evaluator pinning** — an evaluator-form check's `evaluator_script` must live in
   `pack_scripts_dir`; its sha256 must equal `evaluator_sha256`, else `GradingRefused`
   *before* the script runs.
3. **Ownership guard** — if `bb/"specs"` (or a contract/goal file) writes into
   `packs/*/scripts/`, the run fails: `GradingRefused`. Detect by matching the pack
   scripts path or the substring `packs/` + `scripts/` in any `specs/**/*` text.
4. **Evaluator invocation** — an evaluator-form check's `inputs.cmd`, when present, is
   run **first** by the grader (the held-out fixture is never shown to a builder, so the
   grader is the one who produces the artifact). A non-zero producer fails the check
   outright and its run is logged at `bb/"logs"/<id>.produce.json` — grading must never
   fall back to a stale artifact from an earlier run. Then the evaluator is invoked as
   `python <pack_scripts_dir>/<evaluator_script> <artifact>
   <fixture> <expected>` with `heldout = True` appended as the final argv when the check
   sets `heldout: true`. Trust **only** its exit code plus one JSON line of its stdout,
   parsed from the **last** line that parses as JSON into
   `{"passed", "failed", "failures"}`. Non-zero exit = the check failed.
5. **Literal form** — run `cmd` in the sandbox at `bb`, compare `expect.exit_code` and
   optional `expect.stdout_contains`. Failures record the sandbox log path
   (`bb/"logs"/<check_id>.json"`).
6. **Mutation sensitivity** — when `harness.yaml` has `mutation: {fixture, mutated}`,
   run the literal check's `cmd` once per fixture and compare stdout bytes; identical
   outputs append `{"id": ..., "flag": "HARDCODED_SUSPECT"}` to `suspects`.
   A suspect does **not** increment `failed` on its own.

7. **Path tokens** — every string in a check (and in `harness.yaml`'s `mutation`) is
   expanded before use: `<ROOT>` → the absolute `project` root, `<PACK>` → the resolved
   absolute `pack_dir`, both with `/` separators. A token whose value was not supplied
   raises `GradingRefused`, and so does any other `<UPPERCASE>` token left after
   expansion (a typo must never become a literal filename). The ownership guard
   compares the absolute and `<ROOT>`-templated spellings of a path as equal.

Every check writes its sandbox result under `bb/"logs"/`. `grade` never raises on a
failing check — only `GradingRefused` stops it.

### `proofdeck/menus.py` + `proofdeck/receipts.py` (Agent M)

```python
# menus.py
STOP_ID = "stop"
DEFAULT_MENU = [...]                       # 3 options; the STOP_ID one is "Stop and keep what works"
make_menu(options: list[dict], default: str | None = None) -> dict
# -> {"options": [...], "default": str}; each option {"id","label","detail"}
# raises ValueError on >3 options, on a missing STOP_ID option, or on a default
# naming an unknown option.
render_menu(menu: dict) -> str             # numbered markdown list; the default marked "(default)"
# receipts.py
class NoCulprit(RuntimeError)              # raised when no unproven claim is reachable
build_receipt(bb, failing_artifact: str | Path, ledger: dict,
              menu: dict | None = None) -> str
# -> markdown naming: the artifact path, the culprit claim id, its `text`, its
#    `status`, its `evidence`, and the dependency chain "<id> → ... → <artifact>".
#    Ends with a rendered menu that must include STOP_ID.
```

`build_receipt` picks the culprit as the **last** claim in `ledger["claims"]` whose
status is not `RUN` and which is named in the chain recorded at
`bb/"logs"/<artifact stem>.chain.json"` (a JSON list of claim ids). When that file is
absent or names no unproven claim, fall back to the ledger's last non-`RUN` claim;
raise `NoCulprit` only when the ledger has no non-`RUN` claim at all.

### `proofdeck/contract.py` (orchestrator-owned — already implemented, at HEAD)

```python
class ContractChanged(RuntimeError)      # .recorded, .actual
hash_contract(bb) -> str                 # sha256 of bb/"contract.md", "" when absent
freeze(bb, state=None) -> dict           # records the hash into state.json, returns state
verify(bb, state=None) -> tuple[bool, str, str]   # (ok, recorded, actual)
require_match(bb, state=None) -> None    # raises ContractChanged
```

`verify` returns ok=False for an empty hash — "" == "" must never read as a valid
frozen contract. `freeze` raises FileNotFoundError when the run has no state.json.

### `proofdeck/cli.py` + `proofdeck/__main__.py` (Agent C)

`python -m proofdeck <subcommand>`, all subcommands accept `--project <P>` (default: cwd).
Every subcommand prints machine-readable output to stdout and reserves stderr for errors.

| Subcommand | Behaviour | Exit |
|---|---|---|
| `new [--pack NAME] [--run-id ID] [--brief PATH]` | copies `templates/` into a new blackboard (`goal.md`, `contract.md`, `claim_ledger.yaml`, `harness.yaml`, `acceptance.yaml`, `mirror.md`, `verdict.md`), writes `state.json` via `state.new_state` + `contract.freeze`, registers the run, prints run id + blackboard path. Default id `run-YYYYMMDD-HHMMSS`; `--brief` becomes `goal.md` | 0 |
| `status [--run ID]` | prints run id, stage, status, lock state (live/stale/none), budget remaining (budgets minus `retry_counts`/`yield_count`), and `next:` — one plain-language sentence saying what the run is waiting on. No `--run`: the newest run of `--project` | 0 |
| `ledger [--run ID]` | prints each claim (`id`, `status`, `text`) then a count per status | 0 |
| `spike [--run ID] -- CMD...` | refused (exit 2) until the Mirror is approved; then runs CMD via `sandbox.run_command` **inside the run lock**, writes `runs/<next-index>.json`, prints the result JSON | 0 (a non-zero *child* exit is data, not a CLI failure) |
| `lint [--run ID]` | one line per finding, `file:line kind symbol` | 1 if any finding |
| `grade [--run ID] [--pack DIR]` | refused (exit 2) until the Mirror and the Verdict are approved; then prints the counts JSON; `GradingRefused` prints its `reason` | 1 if `failed > 0`, 2 on refusal |
| `receipt [--run ID] --artifact PATH` | prints the receipt text | 0 |
| `mirror [--run ID]` / `verdict [--run ID]` | prints the file, `approved: yes/no — <reason>`, and `next: <plain-language step>` | 0 |
| `approve mirror` / `approve verdict --option N` `[--run ID]` | records the operator's approval under the run lock, prints what was approved + `next:` | 1 if there is nothing valid to approve |
| `advance --to STAGE [--run ID]` | `state.advance` under the run lock | 2 when a gate is closed |
| `resume [--stale DURATION]` | scans the registry newest-first, **silently skips** runs holding a live lock, reclaims the newest unfinished run (stale lock or none), prints `resumed <run_id> at stage <stage>` | 0 |

`DURATION` accepts `20m` / `90s` (minutes default). Run lookup without `--project`
resolves the project from the registry record for that run id, tolerating duplicate lines.
Required tests: `test_new_creates_blackboard_from_templates`,
`test_status_prints_stage_and_budget_remaining`, `test_resume_picks_newest_unfinished`
(plus exit-code coverage for `lint`/`grade` and the `spike` run artifact).

### `packs/_demo` (Agent D)

The demo pack proves the plumbing on something fully judgeable. The transformation is
**pinned here** so the pack, its evaluator, and the end-to-end test cannot drift apart:

- **Input** — a `.txt`, one entry per line: `- YYYY-MM-DD [tag] text`. Blank lines and
  non-matching lines are ignored.
- **Output** — CSV, LF endings: header line `date,label`, then one row per matching
  line: `date,tag`. Rows sorted by date ascending; ties keep input order (stable sort).
  Exactly one trailing newline.
- **Command** — `python specs/solve.py <input.txt> <output.csv>`, which must write the
  file *and* print the same CSV to stdout.

Files: `harness.yaml` (`pack: _demo`, `autonomy: max_gates`, budgets,
`allowlist_extra: []`, `mutation: {fixture: fixtures/in1.txt, mutated:
fixtures/in1.mutated.txt}`), `fixtures/in1.txt`, `fixtures/in1.mutated.txt`,
`goldens/in2.txt`, `goldens/in2.expected.csv` (visible), `heldout/in3.txt`,
`heldout/in3.expected.csv` (never shown to builders), `scripts/check_csv.py`,
`acceptance.yaml`, `README.md`, and `example_solution.py` (the reference spec, shipped
so an operator can run the demo by hand).

`scripts/check_csv.py` argv: `<artifact> <fixture> <expected> [heldout]`. It compares
the artifact to expected after normalizing CRLF→LF, prints exactly one JSON line
`{"passed", "failed", "failures"}`, and exits 0 when equal, else 1.

`acceptance.yaml` has two evaluator-form checks — `visible_golden` (goldens/in2, not
held-out) and `heldout_golden` (`heldout: true`) — each pinning `evaluator_sha256` and
each carrying `inputs.cmd` to produce its artifact under `logs/`. Required tests
(`tests/test_demo_pack.py`): the pack's own files validate against `harness.yaml` and
`acceptance.yaml` schemas; the reference solution passes **both** checks through
`grade.grade`; a hardcoded solution fails `heldout_golden` and trips
`HARDCODED_SUSPECT`; the evaluator's pinned hash matches the shipped script; and
`heldout/` shares no content with `goldens/`.

## Test-file ownership

| File | Owner |
|---|---|
| `tests/test_paths.py`, `tests/test_state.py` | Agent T |
| `tests/test_ledger.py` | Agent L |
| `tests/test_budgets.py` | Agent B |
| `tests/test_lint.py` | Agent N |
| `tests/test_sandbox.py` | Agent S |
| `tests/test_grade.py` | Agent G |
| `tests/test_menus.py`, `tests/test_receipts.py` | Agent M |
| `tests/test_contract.py` | orchestrator |
| `tests/test_cli.py` | Agent C |
| `tests/test_demo_pack.py` | Agent D |
| `tests/test_end_to_end.py` | orchestrator (the trust test — never delegated blind) |

Every agent writes its own `tests/` package marker if needed — `tests/__init__.py`
**must not exist** (it would change pytest's import mode for everyone). If you need a
shared helper, put it in your own test file.

## Test-suite etiquette for parallel agents

- Run **only your own** test file. Other agents' files may be mid-write; a repo-wide
  `pytest` run is the orchestrator's job.
- Never touch `.venv`, `pyproject.toml`, `conftest.py`, or another agent's module.
- Never run `git`, `git commit`, or `uv` — the venv is already installed.
- Tests must use `tmp_path` and the `PROOFDECK_REGISTRY` env var. Never write to the real
  `~/.proofdeck/run_registry.jsonl`.
