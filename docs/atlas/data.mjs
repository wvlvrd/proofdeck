// Single source of truth for the Proofdeck atlas. Build: node <atlas home>/build.mjs → writes SYSTEM.md + atlas.html.
export const META = {
  title: 'Proofdeck',
  artifactUrl: '',
  sourcePath: 'docs/atlas/data.mjs',
  buildCmd: 'node docs/atlas/build.mjs',
  outDir: '.',
  stats: [{ k: 'System', v: 'Proofdeck' }, { k: 'Kind', v: 'pipeline' }, { k: 'Package', v: 'proofdeck/' }],
  intro: `_**This file is the living source of truth for the Proofdeck design.** The interactive atlas is built from the same data._`,
  onePara: `Proofdeck is a project-agnostic multi-agent research harness. One operator drives a run from the CLI and signs off twice — on the Mirror (the agent's plain-language restatement of the goal) before anything runs, and on the Verdict (an honest read plus up to three options) before anything is built; a run is a blackboard directory under <project>/.proofdeck/runs/<run-id>/ seeded from templates. Parallel builder agents each own one control-plane module (claims, budgets, sandbox, grade, …) whose public API is frozen in CONTRACT.md. Every handoff is a structured artifact on disk — never another agent's prose. Enforcement is layered: contract hashing freezes the interface, the ledger pins claim provenance, budgets gate scope, lint bounds spec imports, and an independent adversarial judge (verify/j_run.py) runs 11 scenarios to prove the gates actually bite.`,
  costModel: [
    'Run space per blackboard: one line in ~/.proofdeck/run_registry.jsonl plus one directory of artifacts under <project>/.proofdeck/runs/<run-id>/.',
    'Grade cost is bounded by the number of acceptance checks in acceptance.yaml; a stale artifact is never reused — graders re-produce then judge.',
  ],
  deepDive: '',
  platformGives: 'Python stdlib (ast, subprocess without shell=True, sha256, json), jsonschema markers, pytest for the enforcement proof suite.',
  weOwn: 'The frozen contract (CONTRACT.md), the blackboard layout, the claim-status rules, the run lock + heartbeat, budget counters, the layered gate order, and the independent judge scenarios.',
  filesystem: `proofdeck/\\n  __main__.py · cli.py · paths.py · state.py · contract.py\\n  ledger.py · budgets.py · lint.py · sandbox.py · grade.py\\n  menus.py · receipts.py\\n  packs/_demo/        … fixtures, goldens, heldout, scripts\\n  schemas/            … jsonschema for every artifact\\n  templates/          … starting-point artifacts copied into a run\\n  verify/             … independent adversarial judge (j_run.py \\u2192 j_checks, j_checks2)\\n  tests/              … one test file per module + end_to_end`,
};

export const DECISIONS = [
  { axis: 'Handoff', decision: 'Every agent-to-agent handoff is a structured artifact on disk, never prose.', adr: '[001](../../CONTRACT.md)' },
  { axis: 'Contract freeze', decision: 'Contract is immutable per run: sha256 of contract.md is frozen into state.json and verified before execution.', adr: '[002](../../CONTRACT.md)' },
  { axis: 'Claim provenance', decision: 'Claims carry status RUN|SOURCED|ASSUMED|DEAD; RUN/DEAD require evidence; claims downgrade but are never deleted.', adr: '[003](../../CONTRACT.md)' },
  { axis: 'Grading', decision: 'grade returns counts only, never prose; it is the byte-level guard, not a judge of intent.', adr: '[004](../../CONTRACT.md)' },
  { axis: 'Sandbox boundary', decision: 'Commands run as argv lists only — never shell=True — with a timeout and an artifact log.', adr: '[005](../../CONTRACT.md)' },
  { axis: 'Registry', decision: 'run_registry.jsonl is append-only discovery; it never carries payload or is mutated in place.', adr: '[006](../../CONTRACT.md)' },
];

export const GROUPS = [
  { id: 'op', title: 'Operator' },
  { id: 'spine', title: 'Shared state (the blackboard)' },
  { id: 'plane', title: 'Control plane' },
  { id: 'enfor', title: 'Enforcement & judgment' },
  { id: 'grid', title: 'Assets & independence' },
];

export const NODES = [
  { id: 'OP', code: 'OP', name: 'Operator CLI', short: 'OPERATOR CLI', group: 'op', gx: 1.2, gy: 2.5, w: 3, d: 2, h: 48, kind: 'box',
    one: 'The only way a human drives a run: `python -m proofdeck <subcommand>`.',
    what: 'Subcommands new, status, ledger, spike, lint, grade, receipt, resume. Each prints machine-readable JSON to stdout and reserves stderr for errors. --project defaults to cwd; run lookup falls back to the registry.',
    how: 'Implemented in <code>proofdeck/cli.py</code> wired to <code>proofdeck/__main__.py</code>. Both are <mark>orchestrator-owned</mark> per CONTRACT.md.',
    steps: [['new', 'Copy templates/ into a fresh blackboard, write state.json, freeze the contract, register the run.'], ['spike', 'Run a command through the sandbox inside the run lock, write runs/<next>.json.'], ['status', 'Print run id, stage, status, lock liveness, budget remaining.'], ['resume', 'Scan the registry newest-first, reclaim the newest unfinished run with a stale or absent lock.']],
    cond: [] },

  { id: 'BB', code: 'BB', name: 'Blackboard', short: 'BLACKBOARD', group: 'spine', gx: 5.5, gy: 6.5, w: 3.5, d: 3, h: 30, kind: 'store',
    one: 'The one directory every agent works on — the shared state for a single run.',
    what: 'Each run is <project>/.proofdeck/runs/<run-id>/ holding goal.md, contract.md, claim_ledger.yaml, dossier.yaml, harness.yaml, acceptance.yaml and subdirs fixtures/ specs/ runs/ logs/ receipts/ plus state.json, metrics.jsonl and a .lock file.',
    how: 'Laid out and resolved by <code>proofdeck/paths.py</code>: <code>blackboard(project, run_id)</code>, <code>ensure(bb)</code>, <code>iter_blackboards(project)</code>. The <mark>dossier/proofdeck/acceptance</mark> trio drives lint and grade.',
    steps: [['Create', 'Copy the five template starters, then write state.json and freeze the contract.'], ['Act', 'Agents add artifacts under subdirs; the ledger and state advance in place.'], ['Grade', 'Read acceptance.yaml + harness.yaml, produce artifacts under logs/, evaluate.']],
    cond: [] },

  { id: 'RG', code: 'RG', name: 'Run registry', short: 'RUN REGISTRY', group: 'spine', gx: 9.5, gy: 7.5, w: 2.5, d: 2, h: 20, kind: 'store',
    one: 'One append-only JSONL pointer file naming every run ever started.',
    what: '~/.proofdeck/run_registry.jsonl maps run_id → project + pack + created. Used for discovery only — it never holds payload, and duplicate lines are tolerated.',
    how: '<code>register_run(run_id, project, pack, created)</code> and <code>read_registry()</code> in <code>proofdeck/paths.py</code>. PROOFDECK_REGISTRY env var overrides the path for tests.',
    steps: [['Register', 'new appends one JSONL line.'], ['Resolve', 'Run lookup reads the registry to find a run, tolerating duplicates.'], ['Resume', 'Scans newest-first skipping live locks.']],
    cond: [] },

  { id: 'ST', code: 'ST', name: 'Run state & locks', short: 'STATE & LOCK', group: 'spine', gx: 8.5, gy: 2.5, w: 3, d: 3, h: 64, kind: 'tall',
    one: 'The run lifecycle: stages (mirror → research → verdict → build → grade → done), statuses, and a -on lock that serializes agents.',
    what: 'new_state creates the run dict; save_state writes atomically with a heartbeat; advance moves stage/status; acquire_lock/release_lock/refresh_heartbeat plus stale detection stop two agents corrupting one run.',
    how: 'Entirely <code>proofdeck/state.py</code>: <code>STAGES</code>, <code>STATUSES</code>, <code>STALE_AFTER_MINUTES=20</code>, <code>FALLBACK_BUDGETS</code>, <code>now_iso()</code>, lock helpers, <code>new_state/save_state/load_state/advance/set_budget_key</code>.',
    steps: [['new_state', 'Seed run id, project, pack, autonomy="max_gates", budgets, contract_hash.'], ['lock', 'acquire_lock raises RunLocked if a live lock exists; refresh the heartbeat while working.'], ['advance', 'Move to the next STAGE with active/halted/complete status.'], ['release', 'release_lock frees the run for resume.']],
    cond: [] },

  { id: 'CT', code: 'CT', name: 'Contract freeze', short: 'CONTRACT', group: 'plane', gx: 1.5, gy: 8.5, w: 2.5, d: 2, h: 30, kind: 'gate',
    one: 'Frozen interface guard: the contract hash must not drift mid-run.',
    what: 'Makes CONTRACT.md immutable per run. If the recorded sha256 and the actual contract.md diverge, execution refuses to proceed.',
    how: '<code>proofdeck/contract.py</code>: <code>hash_contract</code> (sha256), <code>freeze</code>, <code>verify(bb) → (ok, recorded, actual)</code> returning ok=False for an empty hash, and <code>require_match</code> raising <mark>ContractChanged</mark>.',
    steps: [['freeze', 'Record the hash into state.json at new.'], ['verify', 'Compare recorded vs actual every time the contract matters.'], ['require_match', 'Raise ContractChanged on any divergence.']],
    cond: [] },

  { id: 'LG', code: 'LG', name: 'Claim ledger', short: 'CLAIM LEDGER', group: 'plane', gx: 6.5, gy: 0, w: 3, d: 3, h: 44, kind: 'box',
    one: 'Built-by-what provenance: every claim is RUN | SOURCED | ASSUMED | DEAD, never deleted.',
    what: 'claim_ledger.yaml holds the claims an agent makes. RUN and DEAD require evidence; SOURCED/ASSUMED never do. A claim is only ever downgraded, and the build gate depends on RUN claims.',
    how: '<code>proofdeck/ledger.py</code>: <code>add_claim/set_status/get_claim/load_ledger/save_ledger/new_ledger</code>, <code>buildable(ledger)</code> (only RUN claims), and <code>require_proven</code> raising <mark>UnprovenClaim</mark> naming every offending id. Invalid transitions raise <code>ValueError</code>.',
    steps: [['add_claim', 'Reject RUN/DEAD without evidence.'], ['buildable', 'Filter to the RUN claims the build may rely on.'], ['require_proven', 'Fail loudly listing every unproven id.']],
    cond: [] },

  { id: 'BU', code: 'BU', name: 'Budgets', short: 'BUDGETS', group: 'plane', gx: 3.5, gy: 6, w: 2.5, d: 2.5, h: 34, kind: 'gate',
    one: 'Scope gate: retries, yields and wall-clock can halt a run before it never ends.',
    what: 'Counters are the only authority. record_retry and record_yield increment-then-judge: the 4th retry or yield halts; check_budgets halts on wall-clock overrun, while token totals stay advisory.',
    how: '<code>proofdeck/budgets.py</code>: <code>OK/HALT</code>, <code>DEFAULT_BUDGETS</code> (must equal state.FALLBACK_BUDGETS), <code>check_budgets</code>, <code>record_retry</code>, <code>record_yield</code>, <code>advisory_token_totals</code> (zeros when metrics.jsonl is absent). No function mutates its input state.',
    steps: [['record_retry', 'Increment retry_counts[module]; HALT when it exceeds max_retries_per_module.'], ['check_budgets', 'HALT on the 4th yield or wall-clock overrun.'], ['advisory', 'Report token totals from metrics.jsonl or zeros.']],
    cond: [] },

  { id: 'LN', code: 'LN', name: 'Spec linter', short: 'SPEC LINTER', group: 'enfor', gx: 10.5, gy: 0, w: 3, d: 2.5, h: 34, kind: 'gate',
    one: 'Binds builders to the dossier primitives: no imports or shell calls outside the allowlist.',
    what: 'Parses spec Python with ast and flags imports of modules not in dossier.primitives nor allowlist_extra, and calls to subprocess.*/os.system whose basename is not allowlisted. Stdlib-only imports are always OK.',
    how: '<code>proofdeck/lint.py</code>: <code>lint_specs(specs_dir, primitives, allowlist_extra)</code> and <code>lint_run(bb)</code>; findings carry {file, line, symbol, kind: import|call, message}.',
    steps: [['parse', 'ast-parse each spec; regex pass for non-Python.'], ['imports', 'Flag imports outside primitives + allowlist.'], ['calls', 'Flag disallowed subprocess/os.system calls.'], ['report', 'Emit findings; CLI exits 1 on any finding.']],
    cond: [] },

  { id: 'SB', code: 'SB', name: 'Sandbox', short: 'SANDBOX', group: 'plane', gx: 5.5, gy: 10.5, w: 3, d: 3, h: 36, kind: 'box',
    one: 'Literal-form command runner: argv lists only, timed, logged to artifacts.',
    what: 'run_command runs a command in a cwd with a timeout, captures stdout/stderr/exit, flags timeouts, never uses shell=True, and writes the result to <artifact_dir>/<index>.json when asked. Never raises on non-zero exit or timeout.',
    how: 'Single public fn <code>sandbox.run_command(argv, cwd, timeout_s=60, artifact_dir, index, env)</code>. Used by the CLI spike command and by grade\'s literal form.',
    steps: [['spawn', 'subprocess.run(argv, timeout=…) with env defaulting to a clean os.environ copy.'], ['capture', 'Return {cmd, cwd, exit_code, timed_out, stdout, stderr, duration_s}.'], ['log', 'Write <artifact_dir>/<index>.json when artifact_dir is set.']],
    cond: [] },

  { id: 'GR', code: 'GR', name: 'Grader', short: 'GRADER', group: 'enfor', gx: 9.5, gy: 5.5, w: 3, d: 3, h: 64, kind: 'gate',
    one: 'The heaviest module — counts only, never prose, with hard refusals for rigged or tampered runs.',
    what: 'grade reads acceptance.yaml + harness.yaml and returns {passed, failed, failures, suspects}. Held-out files found under specs → GradingRefused (rigged-demo guard). Evaluator sha256 must match after living in pack scripts. Ownership guard refuses any spec writing into pack scripts. Mutation sensitivity flags HARDCODED_SUSPECT.',
    how: '<code>proofdeck/grade.py</code> raising <mark>GradingRefused</mark>. Evaluators run as <code>python pack_scripts_dir/<script> <artifact> <fixture> <expected> [heldout]</code>, trusting only exit code + last JSON stdout line.',
    steps: [['guards', 'Held-out, evaluator pinning, ownership refusals run before anything else.'], ['evaluator', 'Producer inputs.cmd runs first, then the pinned evaluator; trust only exit code + JSON.'], ['literal', 'Run cmd in the sandbox, compare expect.exit_code and stdout_contains.'], ['mutate', 'Run literal cmd per fixture, byte-compare for HARDCODED_SUSPECT.']],
    cond: [] },

  { id: 'RC', code: 'RC', name: 'Receipts & menus', short: 'RECEIPT & MENU', group: 'plane', gx: 12.5, gy: 2.5, w: 3, d: 2.5, h: 40, kind: 'box',
    one: 'Turns a failure into an operator-readable receipt naming the one culprit and offering choices.',
    what: 'build_receipt produces markdown naming the failing artifact, the culprit claim id, its text/status/evidence, and the dependency chain <id> → … → <artifact>, ending in a STOP_ID menu. Raises NoCulprit when no non-RUN claim is reachable.',
    how: '<code>proofdeck/receipts.py</code> (culprit = last non-RUN claim in the chain at logs/<stem>.chain.json, else last non-RUN claim) + <code>proofdeck/menus.py</code> (<code>make_menu</code> on ≤3 options with STOP_ID, <code>render_menu</code> as numbered markdown).',
    steps: [['find_culprit', 'Resolve the chain file, then the last non-RUN claim.'], ['build', 'Compose the receipt with artifact, culprit, chain.'], ['render', 'Append the menu including the Stop and keep what works option.']],
    cond: [] },

  { id: 'SP', code: 'SP', name: 'Schemas, templates & packs', short: 'SCHEMA·TPL·PACK', group: 'grid', gx: 13.5, gy: 8.5, w: 3, d: 3, h: 44, kind: 'slab',
    one: 'The static assets: every artifact shape, the run starters, and the judgeable demo pack.',
    what: 'schemas/ has jsonschema for acceptance, claim_ledger, harness, metrics, run_state. templates/ holds goal, contract, claim_ledger, harness.yaml, acceptance.yaml, receipt — copied into a new run. packs/_demo proves the plumbing: pinned transform, fixtures/goldens/heldout, and a sha-pinned evaluator check_csv.py.',
    how: '<code>templates/</code> seeded by CLI new; <code>schemas/</code> validate artifacts; <code>packs/_demo/</code> ships example_solution.py (reference spec) and scripts/check_csv.py the grader calls as the pinned evaluator.',
    steps: [['new', 'Copy templates/ into the blackboard.'], ['validate', 'Check artifacts against schemas/*.json.'], ['grade', 'Evaluate against the pack\'s acceptance.yaml and pinned evaluator.']],
    cond: [] },

  { id: 'JD', code: 'JD', name: 'Adversarial judge', short: 'ADVERSARIAL JUDGE', group: 'grid', gx: 12.5, gy: 12.5, w: 3, d: 2.5, h: 36, kind: 'job',
    one: 'Independent proof that the gates actually bite — 11 scenarios run against the real public API.',
    what: 'A deliberately separate directory that builds fixtures and acceptance, then runs 11 scenarios: honest run, hardcoded cheat caught, rigged demo refused, grader tamper refused, allowlist & ownership, budgets stop, receipt names claim, lock across processes, state lifecycle, sandbox hardening, operator gates.',
    how: '<code>verify/j_run.py</code> orchestrates <code>j_checks.py</code> + <code>j_checks2.py</code> over <code>j_setup.py</code> fixtures. Run it: <code>python verify/j_run.py</code>. It does not import the package under test\'s internals — it attacks through the public API.',
    steps: [['setup', 'j_setup builds the judge workspace and writes acceptance.'], ['run', 'Execute every scenario, catching exceptions per scenario.'], ['report', 'Emit pass/fail per scenario for the whole control plane.']],
    cond: [] },
];

export const FLOWS = [
  { id: 'new', name: 'new — launch a run', hops: [
    ['OP', 'BB', 'copy templates/', { what: 'goal.md, contract.md, claim_ledger.yaml, harness.yaml, acceptance.yaml' }, 'xy'],
    ['OP', 'RG', 'register', { run_id: 'run-20260924-000000', pack: '_demo' }, 'yx'],
    ['BB', 'ST', 'new_state + freeze', { stage: 'mirror', readiness: 'active' }, 'xy'],
  ] },
  { id: 'run', name: 'run — the gated loop', hops: [
    ['OP', 'ST', 'acquire lock', { lock: 'live', heartbeat: 'now' }, 'xy'],
    ['ST', 'SB', 'spike', { cmd: ['python', 'specs/solve.py'], timeout_s: 60 }, 'yx'],
    ['SB', 'BB', 'write artifact', { dir: 'runs', index: 1 }, 'yx'],
    ['ST', 'LG', 'add claims', { status: 'RUN', evidence: true }, 'xy'],
    ['ST', 'LN', 'lint specs', { primitives: [], allowlist_extra: [] }, 'yx'],
    ['ST', 'BU', 'check budgets', { retries: 3, yields: 3, hours: 8 }, 'xy'],
    ['ST', 'GR', 'grade', { acceptance: 'acceptance.yaml', pack_dir: 'packs/_demo' }, 'xy'],
  ] },
  { id: 'fail', name: 'fail — a gate refused, operator decides', hops: [
    ['GR', 'RC', 'grading refused', { reason: 'held-out file under specs' }, 'yx'],
    ['RC', 'OP', 'receipt + menu', { culprit: 'c04', chain: 'c01→c04' }, 'yx'],
    ['OP', 'ST', 'resume / halt', { verdict: 'HALT', next: 'verdict' }, 'xy'],
  ] },
];

export const CH = [
  { id: 'launch', title: 'Launching a run', reveal: ['OP', 'BB', 'RG'],
    lede: `Every run begins the same way: the operator asks the CLI to create a blackboard.`,
    story: `<p>The operator runs <code>python -m proofdeck new</code>. The CLI copies the five template starters into a fresh blackboard under <em>&lt;project&gt;/.proofdeck/runs/&lt;run-id&gt;/</em>, seeds <mark>state.json</mark>, freezes the <mark>contract</mark>, and appends one line to the run registry. The blackboard is the single object every later agent works on.</p>`,
    flow: [['OP', 'BB', 'copy templates/', { what: 'five starters' }], ['OP', 'RG', 'register', { run_id: 'run-20260924' }], ['BB', 'ST', 'new_state + freeze', { stage: 'mirror' }]] },
  { id: 'spine', title: 'The spine: state and lock', reveal: ['ST', 'BB'],
    lede: `One run, one lock, one lifecycle — the thing that keeps parallel agents from corrupting each other.`,
    story: `<p>The run moves through <mark>mirror → research → verdict → build → grade → done</mark> and one of <code>active | halted | complete</code>. Before any agent touches the blackboard it must take the lock and refresh the heartbeat; a stale or missing lock is exactly what <code>resume</code> reclaims.</p>`,
    flow: [['OP', 'ST', 'acquire lock', { live: true }], ['ST', 'ST', 'advance stage', { to: 'research' }], ['ST', 'ST', 'advance stage', { to: 'grade' }]] },
  { id: 'proven', title: 'Claims, budgets, contract', reveal: ['LG', 'BU', 'CT'],
    lede: `Nothing is believed on faith — provenance, scope and the frozen contract stand between an agent and the build.`,
    story: `<p>The ledger pins where every claim came from (built-by-what), budgets stop a run that never ends, and the contract hash means CONTRACT.md cannot drift mid-run. Together they decide whether the run is green to proceed.</p>`,
    flow: [['ST', 'LG', 'add claims', { status: 'RUN', evidence: true }], ['ST', 'BU', 'check budgets', { verdict: 'OK' }], ['ST', 'CT', 'require_match', { ok: true }]] },
  { id: 'enforce', title: 'Enforcement: lint → sandbox → grade', reveal: ['LN', 'SB', 'GR'],
    lede: `The layered gate that makes the rules real at the byte level.`,
    story: `<p>The linter bounds what specs may import and call; the sandbox runs literal commands safely and logs them; the grader refuses rigged or tampered runs outright (held-out guard, sha256 evaluator pinning, ownership guard) and only ever reports <mark>counts</mark>. A stale artifact is never reused — the grader re-produces, then judges.</p>`,
    flow: [['ST', 'LN', 'lint specs', { findings: 0 }], ['ST', 'SB', 'spike', { cmd: ['python', 'specs/solve.py'] }], ['ST', 'GR', 'grade', { passed: 2, failed: 0 }]] },
  { id: 'human', title: 'Humans in the loop', reveal: ['RC'],
    lede: `When a gate refuses, the operator gets a receipt naming the one culprit — not a wall of prose.`,
    story: `<p><code>receipt</code> turns a failure into markdown: the artifact, the culprit claim id, its text/status/evidence, and the chain that built it, ending in a stop-or-continue menu. It raises <mark>NoCulprit</mark> only when no unproven claim exists.</p>`,
    flow: [['GR', 'RC', 'grading refused', { reason: 'evaluator sha mismatch' }], ['RC', 'OP', 'receipt + menu', { culprit: 'c07' }]] },
  { id: 'assets', title: 'The assets that make runs possible', reveal: ['SP'],
    lede: `Every artifact shape, every run starter, and the proof-of-plumbing demo pack.`,
    story: `<p><mark>schemas/</mark> fixes what valid artifacts look like; <mark>templates/</mark> are the five files every new run begins with; <mark>packs/_demo</mark> pins a fully-judgeable transform with fixtures, goldens, a held-out set, and a sha256-pinned evaluator <code>check_csv.py</code> — the reference solution and the grader agree by construction.</p>`,
    flow: [['OP', 'SP', 'copy templates/', { into: 'blackboard' }], ['SP', 'GR', 'grade vs acceptance', { pack: '_demo' }]] },
  { id: 'judge', title: 'The judge that watches the watchers', reveal: ['JD'],
    lede: `An independent adversary proves the gates bite — 11 scenarios against the real public API.`,
    story: `<p>verify/ builds its own fixtures and runs 11 scenarios from the honest run to hardcoded-cheat-caught, rigged-demo-refused and grader-tamper-refused. It attacks through the public API, so a regression in any gate shows up as a red scenario in <code>python verify/j_run.py</code>.</p>`,
    flow: [['JD', 'LG', 'probe claim rules', { scenario: 's2_hardcoded_cheat_caught' }], ['JD', 'GR', 'probe grader guards', { scenario: 's3_rigged_demo_refused' }], ['JD', 'ST', 'probe lock', { scenario: 's8_lock_across_processes' }]] },
  { id: 'all', title: 'The whole system', reveal: [],
    lede: `Everything at once, for free exploration.`,
    story: `<p>Choose which flow runs (bottom left): launch, run, or fail. Hover anything; click to pin; → goes inside. The <mark>Open questions</mark> tab lists every question by ID. The spine (blackboard + registry) is the shared substrate every flow touches.</p>`,
    flow: null },
];

export const HOW_HTML = `<div class="eyebrow">Proofdeck</div><h1 class="t">How it's built</h1><div class="sub">a pipeline harness: run a blackboard, gate it hard, judge it from outside</div>
<h3 class="sec">Architecture in one line</h3><p>An <mark>operator</mark> creates a <mark>blackboard</mark> per run; parallel builder agents each own one control-plane module frozen in <code>CONTRACT.md</code>; a <mark>layered gate</mark> (contract freeze → ledger → budgets → lint → sandbox → grade) enforces the rules, and an independent <mark>adversarial judge</mark> (verify/) proves the gates bite.</p>
<h3 class="sec">Control plane (proofdeck/)</h3><pre>__main__.py  python -m proofdeck entry
cli.py       operator subcommands: new status ledger spike lint grade receipt resume
paths.py     blackboard + run registry + subdir layout
state.py     stages, statuses, lock/heartbeat, atomic state writes
contract.py  sha256 freeze + verify + require_match
ledger.py    claim provenance (RUN/SOURCED/ASSUMED/DEAD, evidence rules)
budgets.py   OK/HALT retry/yield/wall-clock counters
sandbox.py   run_command — argv lists only, timed, artifact-logged
lint.py      spec import + shell-call allowlist via ast
grade.py     counts-only grader with held-out/tamper/ownership refusals
menus.py     ≤3-option STOP menu
receipts.py  failure receipt naming the one culprit + dependency chain</pre>
<h3 class="sec">Shared state</h3><pre>&lt;project&gt;/.proofdeck/runs/&lt;run-id&gt;/   the blackboard
  goal.md contract.md claim_ledger.yaml dossier.yaml
  harness.yaml acceptance.yaml state.json metrics.jsonl .lock
  fixtures/ specs/ runs/ logs/ receipts/
~/.proofdeck/run_registry.jsonl                 append-only discovery</pre>
<h3 class="sec">Assets (static)</h3><pre>schemas/   jsonschema for acceptance · claim_ledger · harness · metrics · run_state
templates/ goal · contract · claim_ledger · harness.yaml · acceptance.yaml · receipt
packs/_demo  fixtures/ golden/ heldout/ scripts/check_csv.py example_solution.py</pre>
<h3 class="sec">Independence</h3><pre>verify/j_run.py + j_checks.py + j_checks2.py — 11 adversarial
scenarios run through the public API, never package internals.</pre>`;