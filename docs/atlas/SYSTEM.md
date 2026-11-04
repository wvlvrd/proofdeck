# Proofdeck — System Definition

_**This file is the living source of truth for the Proofdeck design.** The interactive atlas is built from the same data._

_Question status: **0 open · 0 resolved**._

## One paragraph

Proofdeck is a project-agnostic multi-agent research harness. One operator drives a run from the CLI and signs off twice — on the Mirror (the agent's plain-language restatement of the goal) before anything runs, and on the Verdict (an honest read plus up to three options) before anything is built; a run is a blackboard directory under <project>/.proofdeck/runs/<run-id>/ seeded from templates. Parallel builder agents each own one control-plane module (claims, budgets, sandbox, grade, …) whose public API is frozen in CONTRACT.md. Every handoff is a structured artifact on disk — never another agent's prose. Enforcement is layered: contract hashing freezes the interface, the ledger pins claim provenance, budgets gate scope, lint bounds spec imports, and an independent adversarial judge (verify/j_run.py) runs 11 scenarios to prove the gates actually bite.

## Decisions locked

| Axis | Decision | ADR |
|---|---|---|
| Handoff | Every agent-to-agent handoff is a structured artifact on disk, never prose. | [001](../../CONTRACT.md) |
| Contract freeze | Contract is immutable per run: sha256 of contract.md is frozen into state.json and verified before execution. | [002](../../CONTRACT.md) |
| Claim provenance | Claims carry status RUN|SOURCED|ASSUMED|DEAD; RUN/DEAD require evidence; claims downgrade but are never deleted. | [003](../../CONTRACT.md) |
| Grading | grade returns counts only, never prose; it is the byte-level guard, not a judge of intent. | [004](../../CONTRACT.md) |
| Sandbox boundary | Commands run as argv lists only — never shell=True — with a timeout and an artifact log. | [005](../../CONTRACT.md) |
| Registry | run_registry.jsonl is append-only discovery; it never carries payload or is mutated in place. | [006](../../CONTRACT.md) |

## Cost model

Run space per blackboard: one line in ~/.proofdeck/run_registry.jsonl plus one directory of artifacts under <project>/.proofdeck/runs/<run-id>/.
Grade cost is bounded by the number of acceptance checks in acceptance.yaml; a stale artifact is never reused — graders re-produce then judge.
## Reading order (the atlas chapters)

1. **Launching a run** — Every run begins the same way: the operator asks the CLI to create a blackboard. _(adds OP, BB, RG)_
2. **The spine: state and lock** — One run, one lock, one lifecycle — the thing that keeps parallel agents from corrupting each other. _(adds ST, BB)_
3. **Claims, budgets, contract** — Nothing is believed on faith — provenance, scope and the frozen contract stand between an agent and the build. _(adds LG, BU, CT)_
4. **Enforcement: lint → sandbox → grade** — The layered gate that makes the rules real at the byte level. _(adds LN, SB, GR)_
5. **Humans in the loop** — When a gate refuses, the operator gets a receipt naming the one culprit — not a wall of prose. _(adds RC)_
6. **The assets that make runs possible** — Every artifact shape, every run starter, and the proof-of-plumbing demo pack. _(adds SP)_
7. **The judge that watches the watchers** — An independent adversary proves the gates bite — 11 scenarios against the real public API. _(adds JD)_
8. **The whole system** — Everything at once, for free exploration.

## Structures

### Operator

#### OP · Operator CLI

**In one line.** The only way a human drives a run: `python -m proofdeck `.

**What it does.** Subcommands new, status, ledger, spike, lint, grade, receipt, resume. Each prints machine-readable JSON to stdout and reserves stderr for errors. --project defaults to cwd; run lookup falls back to the registry.

**How it's built.** Implemented in `proofdeck/cli.py` wired to `proofdeck/__main__.py`. Both are **orchestrator-owned** per CONTRACT.md.

**Steps in execution.**

1. **new** — Copy templates/ into a fresh blackboard, write state.json, freeze the contract, register the run.
2. **spike** — Run a command through the sandbox inside the run lock, write runs/<next>.json.
3. **status** — Print run id, stage, status, lock liveness, budget remaining.
4. **resume** — Scan the registry newest-first, reclaim the newest unfinished run with a stale or absent lock.

### Shared state (the blackboard)

#### BB · Blackboard

**In one line.** The one directory every agent works on — the shared state for a single run.

**What it does.** Each run is /.proofdeck/runs// holding goal.md, contract.md, claim_ledger.yaml, dossier.yaml, harness.yaml, acceptance.yaml and subdirs fixtures/ specs/ runs/ logs/ receipts/ plus state.json, metrics.jsonl and a .lock file.

**How it's built.** Laid out and resolved by `proofdeck/paths.py`: `blackboard(project, run_id)`, `ensure(bb)`, `iter_blackboards(project)`. The **dossier/proofdeck/acceptance** trio drives lint and grade.

**Steps in execution.**

1. **Create** — Copy the five template starters, then write state.json and freeze the contract.
2. **Act** — Agents add artifacts under subdirs; the ledger and state advance in place.
3. **Grade** — Read acceptance.yaml + harness.yaml, produce artifacts under logs/, evaluate.

#### RG · Run registry

**In one line.** One append-only JSONL pointer file naming every run ever started.

**What it does.** ~/.proofdeck/run_registry.jsonl maps run_id → project + pack + created. Used for discovery only — it never holds payload, and duplicate lines are tolerated.

**How it's built.** `register_run(run_id, project, pack, created)` and `read_registry()` in `proofdeck/paths.py`. PROOFDECK_REGISTRY env var overrides the path for tests.

**Steps in execution.**

1. **Register** — new appends one JSONL line.
2. **Resolve** — Run lookup reads the registry to find a run, tolerating duplicates.
3. **Resume** — Scans newest-first skipping live locks.

#### ST · Run state & locks

**In one line.** The run lifecycle: stages (mirror → research → verdict → build → grade → done), statuses, and a -on lock that serializes agents.

**What it does.** new_state creates the run dict; save_state writes atomically with a heartbeat; advance moves stage/status; acquire_lock/release_lock/refresh_heartbeat plus stale detection stop two agents corrupting one run.

**How it's built.** Entirely `proofdeck/state.py`: `STAGES`, `STATUSES`, `STALE_AFTER_MINUTES=20`, `FALLBACK_BUDGETS`, `now_iso()`, lock helpers, `new_state/save_state/load_state/advance/set_budget_key`.

**Steps in execution.**

1. **new_state** — Seed run id, project, pack, autonomy="max_gates", budgets, contract_hash.
2. **lock** — acquire_lock raises RunLocked if a live lock exists; refresh the heartbeat while working.
3. **advance** — Move to the next STAGE with active/halted/complete status.
4. **release** — release_lock frees the run for resume.

### Control plane

#### CT · Contract freeze

**In one line.** Frozen interface guard: the contract hash must not drift mid-run.

**What it does.** Makes CONTRACT.md immutable per run. If the recorded sha256 and the actual contract.md diverge, execution refuses to proceed.

**How it's built.** `proofdeck/contract.py`: `hash_contract` (sha256), `freeze`, `verify(bb) → (ok, recorded, actual)` returning ok=False for an empty hash, and `require_match` raising **ContractChanged**.

**Steps in execution.**

1. **freeze** — Record the hash into state.json at new.
2. **verify** — Compare recorded vs actual every time the contract matters.
3. **require_match** — Raise ContractChanged on any divergence.

#### LG · Claim ledger

**In one line.** Built-by-what provenance: every claim is RUN | SOURCED | ASSUMED | DEAD, never deleted.

**What it does.** claim_ledger.yaml holds the claims an agent makes. RUN and DEAD require evidence; SOURCED/ASSUMED never do. A claim is only ever downgraded, and the build gate depends on RUN claims.

**How it's built.** `proofdeck/ledger.py`: `add_claim/set_status/get_claim/load_ledger/save_ledger/new_ledger`, `buildable(ledger)` (only RUN claims), and `require_proven` raising **UnprovenClaim** naming every offending id. Invalid transitions raise `ValueError`.

**Steps in execution.**

1. **add_claim** — Reject RUN/DEAD without evidence.
2. **buildable** — Filter to the RUN claims the build may rely on.
3. **require_proven** — Fail loudly listing every unproven id.

#### BU · Budgets

**In one line.** Scope gate: retries, yields and wall-clock can halt a run before it never ends.

**What it does.** Counters are the only authority. record_retry and record_yield increment-then-judge: the 4th retry or yield halts; check_budgets halts on wall-clock overrun, while token totals stay advisory.

**How it's built.** `proofdeck/budgets.py`: `OK/HALT`, `DEFAULT_BUDGETS` (must equal state.FALLBACK_BUDGETS), `check_budgets`, `record_retry`, `record_yield`, `advisory_token_totals` (zeros when metrics.jsonl is absent). No function mutates its input state.

**Steps in execution.**

1. **record_retry** — Increment retry_counts[module]; HALT when it exceeds max_retries_per_module.
2. **check_budgets** — HALT on the 4th yield or wall-clock overrun.
3. **advisory** — Report token totals from metrics.jsonl or zeros.

#### SB · Sandbox

**In one line.** Literal-form command runner: argv lists only, timed, logged to artifacts.

**What it does.** run_command runs a command in a cwd with a timeout, captures stdout/stderr/exit, flags timeouts, never uses shell=True, and writes the result to /.json when asked. Never raises on non-zero exit or timeout.

**How it's built.** Single public fn `sandbox.run_command(argv, cwd, timeout_s=60, artifact_dir, index, env)`. Used by the CLI spike command and by grade's literal form.

**Steps in execution.**

1. **spawn** — subprocess.run(argv, timeout=…) with env defaulting to a clean os.environ copy.
2. **capture** — Return {cmd, cwd, exit_code, timed_out, stdout, stderr, duration_s}.
3. **log** — Write <artifact_dir>/<index>.json when artifact_dir is set.

#### RC · Receipts & menus

**In one line.** Turns a failure into an operator-readable receipt naming the one culprit and offering choices.

**What it does.** build_receipt produces markdown naming the failing artifact, the culprit claim id, its text/status/evidence, and the dependency chain  → … → , ending in a STOP_ID menu. Raises NoCulprit when no non-RUN claim is reachable.

**How it's built.** `proofdeck/receipts.py` (culprit = last non-RUN claim in the chain at logs/.chain.json, else last non-RUN claim) + `proofdeck/menus.py` (`make_menu` on ≤3 options with STOP_ID, `render_menu` as numbered markdown).

**Steps in execution.**

1. **find_culprit** — Resolve the chain file, then the last non-RUN claim.
2. **build** — Compose the receipt with artifact, culprit, chain.
3. **render** — Append the menu including the Stop and keep what works option.

### Enforcement & judgment

#### LN · Spec linter

**In one line.** Binds builders to the dossier primitives: no imports or shell calls outside the allowlist.

**What it does.** Parses spec Python with ast and flags imports of modules not in dossier.primitives nor allowlist_extra, and calls to subprocess.*/os.system whose basename is not allowlisted. Stdlib-only imports are always OK.

**How it's built.** `proofdeck/lint.py`: `lint_specs(specs_dir, primitives, allowlist_extra)` and `lint_run(bb)`; findings carry {file, line, symbol, kind: import|call, message}.

**Steps in execution.**

1. **parse** — ast-parse each spec; regex pass for non-Python.
2. **imports** — Flag imports outside primitives + allowlist.
3. **calls** — Flag disallowed subprocess/os.system calls.
4. **report** — Emit findings; CLI exits 1 on any finding.

#### GR · Grader

**In one line.** The heaviest module — counts only, never prose, with hard refusals for rigged or tampered runs.

**What it does.** grade reads acceptance.yaml + harness.yaml and returns {passed, failed, failures, suspects}. Held-out files found under specs → GradingRefused (rigged-demo guard). Evaluator sha256 must match after living in pack scripts. Ownership guard refuses any spec writing into pack scripts. Mutation sensitivity flags HARDCODED_SUSPECT.

**How it's built.** `proofdeck/grade.py` raising **GradingRefused**. Evaluators run as `python pack_scripts_dir/    [heldout]`, trusting only exit code + last JSON stdout line.

**Steps in execution.**

1. **guards** — Held-out, evaluator pinning, ownership refusals run before anything else.
2. **evaluator** — Producer inputs.cmd runs first, then the pinned evaluator; trust only exit code + JSON.
3. **literal** — Run cmd in the sandbox, compare expect.exit_code and stdout_contains.
4. **mutate** — Run literal cmd per fixture, byte-compare for HARDCODED_SUSPECT.

### Assets & independence

#### SP · Schemas, templates & packs

**In one line.** The static assets: every artifact shape, the run starters, and the judgeable demo pack.

**What it does.** schemas/ has jsonschema for acceptance, claim_ledger, harness, metrics, run_state. templates/ holds goal, contract, claim_ledger, harness.yaml, acceptance.yaml, receipt — copied into a new run. packs/_demo proves the plumbing: pinned transform, fixtures/goldens/heldout, and a sha-pinned evaluator check_csv.py.

**How it's built.** `templates/` seeded by CLI new; `schemas/` validate artifacts; `packs/_demo/` ships example_solution.py (reference spec) and scripts/check_csv.py the grader calls as the pinned evaluator.

**Steps in execution.**

1. **new** — Copy templates/ into the blackboard.
2. **validate** — Check artifacts against schemas/*.json.
3. **grade** — Evaluate against the pack's acceptance.yaml and pinned evaluator.

#### JD · Adversarial judge

**In one line.** Independent proof that the gates actually bite — 11 scenarios run against the real public API.

**What it does.** A deliberately separate directory that builds fixtures and acceptance, then runs 11 scenarios: honest run, hardcoded cheat caught, rigged demo refused, grader tamper refused, allowlist & ownership, budgets stop, receipt names claim, lock across processes, state lifecycle, sandbox hardening, operator gates.

**How it's built.** `verify/j_run.py` orchestrates `j_checks.py` + `j_checks2.py` over `j_setup.py` fixtures. Run it: `python verify/j_run.py`. It does not import the package under test's internals — it attacks through the public API.

**Steps in execution.**

1. **setup** — j_setup builds the judge workspace and writes acceptance.
2. **run** — Execute every scenario, catching exceptions per scenario.
3. **report** — Emit pass/fail per scenario for the whole control plane.

## Flows (representative packets)

Payload shapes are what the design implies, not measured traffic.

### new — launch a run

| # | From → To | Packet | Representative payload |
|---|---|---|---|
| 1 | OP → BB | copy templates/ | `{"what":"goal.md, contract.md, claim_ledger.yaml, harness.yaml, acceptance.yaml"}` |
| 2 | OP → RG | register | `{"run_id":"run-20260924-000000","pack":"_demo"}` |
| 3 | BB → ST | new_state + freeze | `{"stage":"mirror","readiness":"active"}` |

### run — the gated loop

| # | From → To | Packet | Representative payload |
|---|---|---|---|
| 1 | OP → ST | acquire lock | `{"lock":"live","heartbeat":"now"}` |
| 2 | ST → SB | spike | `{"cmd":["python","specs/solve.py"],"timeout_s":60}` |
| 3 | SB → BB | write artifact | `{"dir":"runs","index":1}` |
| 4 | ST → LG | add claims | `{"status":"RUN","evidence":true}` |
| 5 | ST → LN | lint specs | `{"primitives":[],"allowlist_extra":[]}` |
| 6 | ST → BU | check budgets | `{"retries":3,"yields":3,"hours":8}` |
| 7 | ST → GR | grade | `{"acceptance":"acceptance.yaml","pack_dir":"packs/_demo"}` |

### fail — a gate refused, operator decides

| # | From → To | Packet | Representative payload |
|---|---|---|---|
| 1 | GR → RC | grading refused | `{"reason":"held-out file under specs"}` |
| 2 | RC → OP | receipt + menu | `{"culprit":"c04","chain":"c01→c04"}` |
| 3 | OP → ST | resume / halt | `{"verdict":"HALT","next":"verdict"}` |

## Questions — index

Reference by ID. ✓ resolved (with date) · otherwise open.


## What the platform gives vs what we own

**Platform gives:** Python stdlib (ast, subprocess without shell=True, sha256, json), jsonschema markers, pytest for the enforcement proof suite.

**We own:** The frozen contract (CONTRACT.md), the blackboard layout, the claim-status rules, the run lock + heartbeat, budget counters, the layered gate order, and the independent judge scenarios.

## Planned filesystem

```
proofdeck/\n  __main__.py · cli.py · paths.py · state.py · contract.py\n  ledger.py · budgets.py · lint.py · sandbox.py · grade.py\n  menus.py · receipts.py\n  packs/_demo/        … fixtures, goldens, heldout, scripts\n  schemas/            … jsonschema for every artifact\n  templates/          … starting-point artifacts copied into a run\n  verify/             … independent adversarial judge (j_run.py \u2192 j_checks, j_checks2)\n  tests/              … one test file per module + end_to_end
```

## How this file is maintained

Generated from `docs/atlas/data.mjs` by `node docs/atlas/build.mjs`, which also builds the interactive atlas (`atlas.html`). Edit the data file, rebuild, republish — never edit this file by hand.
