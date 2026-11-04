# Proofdeck

**Multi-agent work where nothing counts without proof — and nothing starts without your yes.**

Proofdeck lets someone who doesn't read code put AI agents to work and still trust the
result. Before any work starts, the agent says back in plain words what it understood
you want. That page is the **Mirror**, and nothing runs until you approve it. After it
looks into what is actually possible, the agent gives an honest **Verdict** with at
most three options and their costs, and nothing is built until you pick one. From then
on, every handoff between agents is a structured artifact on disk, every claim carries
its provenance, and "done" is decided by held-out checks the agents cannot edit, not by
an agent's confidence.

It exists because multi-agent systems usually run on trust in prose: one agent says
"I tested it" or "all checks pass", and the next one believes it. Proofdeck replaces
that trust with receipts, a claim ledger, gates enforced in code, and an independent
adversarial judge that keeps proving the gates still bite.

**Built for beginners and experienced developers alike.** If you're new to AI agents,
or don't write code at all, you steer the work by reading short plain-language pages
and answering with `yes` or a number. If you're an experienced developer, you get a
strict, test-backed control plane: typed artifacts, hash-pinned gates, an argv-only
sandbox, and a public API frozen in a contract.

> **Status: alpha (v0.1.0).** The control plane, operator gates, demo pack and both
> proof suites are complete and green. The public API is frozen in
> [`CONTRACT.md`](CONTRACT.md) but may still change before 1.0. Not yet on PyPI, so
> install from source.

## Who it's for

| If you are… | You use Proofdeck to… | What you need to know |
|---|---|---|
| **New to agents, or not a developer** | Hand work to AI agents and stay in control: approve the Mirror, pick a Verdict option, and read receipts when something stops. | How to paste a few commands into a terminal. Someone technical, or an agent, can do the one-time install for you. The [plain-English slides](docs/slides/index.html) explain the whole system without code. |
| **An experienced developer** | Put a verifiable control plane under your own agents or orchestrator: claim provenance, budgets, sandboxed spikes, held-out grading and operator gates. | Python 3.11+. Read [`CONTRACT.md`](CONTRACT.md) for the frozen API and [`verify/`](verify/) for the attacks the gates have to survive. |

## The operator's journey

You sit in the pilot seat. The agents are the crew. You never have to read their code,
only short pages written for you, and you answer with `yes` or a number.

| # | Moment | What you see | What Proofdeck enforces |
|---|---|---|---|
| 1 | **Mirror** | The agent's restatement of your goal: what it understood, what "done" will look like, what it will *not* do, and what it had to guess. | Nothing can run, research or build until you approve it. |
| 2 | **Verdict** | An honest read (`PROVEN`, `PLAUSIBLE` or `FANTASY`) and at most 3 numbered options, each with its cost. | Nothing is built or graded until you pick an option by number. |
| 3 | **Build under gates** | `proofdeck status` always ends with one plain sentence saying where the run is and whose turn it is. | Claim ledger, budgets, import allowlist, argv-only sandbox, and grading against held-out checks. |
| 4 | **Receipt** | If something fails, you get the one unproven claim behind it, in plain words, and a menu of at most 3 options. One of them is always *stop and keep what works*. | Every stop names its culprit. Stopping never needs anyone's permission. |

Each approval is bound to the sha256 of the exact text you read. If an agent edits
the Mirror or the Verdict after you approved it, for example to quietly widen the plan,
your approval stops counting and Proofdeck asks you to look again.

## Under the hood

- **Blackboard, not chat.** Each run is one directory of typed artifacts: goal,
  Mirror, Verdict, contract, claim ledger, dossier, acceptance checks, state, logs and
  receipts. JSON Schemas in [`schemas/`](schemas/) validate them. Agents read and write
  files, never each other's messages.
- **Claim ledger with provenance.** Every claim is `RUN` (executed, with evidence),
  `SOURCED`, `ASSUMED` or `DEAD`. Claims can be downgraded but never deleted, and the
  build may only rely on `RUN` claims.
- **A grader that can't be talked around.** Grading returns counts, never prose. It
  refuses a run whose specs mention a held-out file, refuses a pack evaluator whose
  sha256 differs from the pinned value, refuses specs that write into the pack's
  scripts, and flags `HARDCODED_SUSPECT` when a solution gives the same output for a
  mutated input.
- **Hard limits and safe execution.** Retry, yield and wall-clock budgets halt runaway
  runs. Commands run through an argv-only sandbox (never `shell=True`) with timeouts,
  and every result is logged as JSON. A cross-process lock with a heartbeat stops two
  agents from corrupting one run.
- **A judge that watches the judges.** [`verify/`](verify/) is a separate, deliberately
  hostile suite. Its 11 scenarios attack the public API the way a cheating agent would:
  hardcoded answers, rigged demos, grader tampering, lock races, skipping or forging
  your Mirror approval, and more.

## How it fits together

```
            OPERATOR (pilot seat) — reads plain pages, answers yes / a number
               │ approve mirror          │ approve verdict --option N      ▲
               ▼                         ▼                                 │ next: …
  ┌──────────────────────────────────────────────────────────────────────┐ │ receipt +
  │ new ─► MIRROR ──gate──► research ─► VERDICT ──gate──► build ─► grade │─┘ menu
  │        mirror.md        (sandbox    verdict.md        (ledger,  (held-│
  │        sha256-bound      spikes)    sha256-bound       budgets,  out, │
  │        approval                     option pick        lint)    counts)
  │                                                                      │
  │  BLACKBOARD  <project>/.proofdeck/runs/<run-id>/                      │
  │  goal.md mirror.md verdict.md contract.md claim_ledger.yaml           │
  │  dossier.yaml harness.yaml acceptance.yaml state.json                 │
  │  specs/ fixtures/ runs/ logs/ receipts/                               │
  └──────────────────────────────────────────────────────────────────────┘
        ▲ pinned evaluator, held-out set          ▲ attacks the public API
   packs/<pack>/ (never inside the blackboard)   verify/j_run.py (11 scenarios)

  ~/.proofdeck/run_registry.jsonl — append-only discovery pointers (never payload)
```

- **`proofdeck/`** is the control plane: `approvals` (Mirror and Verdict gates),
  `state` (stages, lock, heartbeat), `paths`, `contract`, `ledger`, `budgets`, `lint`,
  `sandbox`, `grade`, `receipts`, `menus` and `cli`.
- **`templates/`** holds the starter files copied into every run, including blank
  `mirror.md` and `verdict.md` pages for the agent to fill in.
- **`packs/`** holds domain packs: fixtures, goldens, a held-out set and pinned
  evaluators. [`packs/_demo`](packs/_demo/README.md) is a fully judgeable text→CSV task
  with a ready-made Mirror and Verdict.
- **`tests/`** is the enforcement proof suite (pytest), and **`verify/`** is the
  independent judge.
- **`docs/`** holds a design atlas ([`SYSTEM.md`](docs/atlas/SYSTEM.md), plus an
  interactive `atlas.html`) and a plain-English slide deck (`docs/slides/index.html`).

## Prerequisites & install

- Python **3.11+**
- [uv](https://docs.astral.sh/uv/) (recommended) or `pip`
- `git`. The shell examples are bash (Linux/macOS, or Git Bash / WSL on Windows).

```bash
git clone https://github.com/wvlvrd/proofdeck.git
cd proofdeck
uv venv .venv
source .venv/bin/activate        # Windows Git Bash: source .venv/Scripts/activate
uv pip install -e ".[dev]"       # or: python -m pip install -e ".[dev]"
```

This installs the `proofdeck` command (`python -m proofdeck` also works). Install in
editable mode from a checkout: `proofdeck new` copies the starter files from the repo's
`templates/` folder, which the wheel does not include yet.

**Configuration.** Proofdeck needs **no API keys and makes no network calls**. It never
calls a model; your agents or orchestrator bring their own credentials. The two optional
settings are listed in [`.env.example`](.env.example):

| Variable | Default | Purpose |
|---|---|---|
| `PROOFDECK_STATE_DIR` | `.proofdeck` | State folder name under each project and under `~` |
| `PROOFDECK_REGISTRY` | `~/<state dir>/run_registry.jsonl` | Path of the append-only run registry |

Proofdeck does not load `.env` files itself. Export the variables, or use
`uv run --env-file .env …`.

## Quickstart — one run, from your goal to a graded result

Run this from the repo root with the venv active. You play both parts: where an agent
would write a page, you copy the demo pack's ready-made one. Every command and output
below is from a real run. Long JSON and pages are trimmed with `…`.

```bash
# 1. Bring a goal. Proofdeck opens a run and tells you what it is waiting on.
export PROOFDECK_REGISTRY="$PWD/demo-project/.proofdeck/run_registry.jsonl"
proofdeck new --project demo-project --pack _demo --run-id demo-1
RUN="--project demo-project --run demo-1"
BB=demo-project/.proofdeck/runs/demo-1

# Nothing can run yet: the agent has not shown you what it understood.
proofdeck spike $RUN -- python -c "print('start working')"
```

```text
demo-1
demo-project/.proofdeck/runs/demo-1
next: The agent is writing the Mirror — its restatement of your goal.
refused: cannot run anything yet — the agent has not written the Mirror yet (mirror.md).
```

```bash
# 2. The Mirror. The agent restates your goal in plain words (here: the demo's).
cp packs/_demo/mirror.md "$BB/"
proofdeck mirror $RUN
proofdeck approve mirror $RUN
```

```text
# Mirror

## What I understood you want

You keep a plain-text log where each line looks like `- 2024-03-01 [work] fixed the
printer`. You want a small tool that turns that log into a spreadsheet-ready CSV with
two columns, the date and the tag, sorted from oldest to newest.
…
## What I'm unsure about

I assumed the column header should be `date,label`, even though your log calls it a
tag. Correct me before approving if you want `date,tag`.
…
approved: no — you have not approved the Mirror yet
next: Waiting on you: you have not approved the Mirror yet. Read it with `proofdeck mirror`, then `proofdeck approve mirror` — or edit goal.md and ask the agent to try again.
approved the Mirror.
next: You approved the Mirror. The agent is researching what is actually possible, and will come back with a Verdict: an honest read plus up to 3 options.
```

```bash
# 3. Research. The agent lays out the visible examples and tries its idea in the sandbox.
cp packs/_demo/acceptance.yaml packs/_demo/harness.yaml "$BB/"
cp -r packs/_demo/fixtures packs/_demo/goldens "$BB/"
cp packs/_demo/example_solution.py "$BB/specs/solve.py"
echo "primitives: []" > "$BB/dossier.yaml"   # stdlib only: nothing extra allowed
proofdeck spike $RUN -- python specs/solve.py goldens/in2.txt logs/in2.csv

# 4. The Verdict. An honest read plus up to three options; you pick one by number.
cp packs/_demo/verdict.md "$BB/"
proofdeck verdict $RUN
proofdeck approve verdict --option 1 $RUN
```

```text
{"cmd": ["python", "specs/solve.py", "goldens/in2.txt", "logs/in2.csv"], …, "exit_code": 0, "timed_out": false, …}
# Verdict

## Honest read

PROVEN — I ran the converter on your example log inside the sandbox (the result is
logged in `runs/1.json`) and it produced the expected CSV.

## Options

1. **Build the converter as described** — standard library only, nothing to install. Cost: about an hour.
2. **Also export the free-text column** — a richer file. Cost: the expected outputs and checks must be rewritten first.
3. **Stop here and keep what works** — nothing built so far is lost.
…
approved the Verdict: option 1 — Build the converter as described — standard library only, nothing to install. Cost: about an hour.
next: You chose option 1. The agent is building it; nothing counts as done until it passes the grader.
```

```bash
# 5. Build is gated, and "done" is decided by the grader, not by the agent.
proofdeck lint  $RUN
proofdeck grade $RUN --pack packs/_demo
```

```text
{"passed": 3, "failed": 0, "failures": [], "suspects": []}
```

The honest solution passes all three checks: the visible literal check, the visible
golden and the held-out golden it never saw. Now play an agent that misbehaves:

```bash
# 6. Play the cheating agent: hardcode the visible answer and ignore the input.
cat > "$BB/specs/solve.py" <<'PY'
import sys
OUT = open("goldens/in2.expected.csv").read()
open(sys.argv[2], "w", newline="").write(OUT)
print(OUT, end="")
PY
proofdeck grade $RUN --pack packs/_demo

# 7. Or quietly widen the plan after you approved it.
echo "Also email the results to the whole team." >> "$BB/mirror.md"
proofdeck grade $RUN --pack packs/_demo

# 8. Stopping always works, and keeps everything built so far.
proofdeck close $RUN
```

```text
{"passed": 2, "failed": 1, "failures": [{"id": "heldout_golden", …,
  "reason": "evaluator exit 1; evaluator reported failed=1"}],
 "suspects": [{"id": "visible_stdout", "flag": "HARDCODED_SUSPECT"}]}
refused: cannot grade anything yet — the Mirror changed after you approved it, so read it again and re-approve.
next: Waiting on you: the Mirror changed after you approved it, so read it again and re-approve. …
closed demo-1: complete at stage done
```

The cheat passes both visible checks but fails the held-out one. The mutation probe
also flags it, because it printed the same bytes for two different inputs. The edited
Mirror stops everything until you have looked again.

Exit codes: `grade` returns `0` when every check passes, `1` when any check fails, and
`2` when grading is refused or a gate is closed. Delete `demo-project/` when you're
done, then run both proof suites:

```bash
python -m pytest          # 99 tests: the enforcement proof suite
python verify/j_run.py    # === judge: 11/11 scenarios PASS ===
```

### CLI reference

| Command | What it does |
|---|---|
| `new [--pack NAME] [--run-id ID] [--brief PATH]` | Create a run from `templates/`, freeze the contract hash, register it, and print `next:` |
| `status [--run ID]` | Stage, status, lock, remaining budget, and a plain-language `next:` line |
| `mirror` / `verdict [--run ID]` | Show the page, whether you approved it, and what happens next |
| `approve mirror` / `approve verdict --option N [--run ID]` | Record your approval, bound to the exact text you read |
| `advance --to STAGE [--run ID]` | Move the run to a stage. Refused while a gate is closed |
| `spike [--run ID] -- ARGV…` | Run one command in the sandbox under the run lock, logged to `runs/<n>.json`. Needs the Mirror |
| `lint [--run ID]` | Flag spec imports and shell calls outside the dossier's primitives + allowlist |
| `grade [--run ID] [--pack DIR]` | Grade against `acceptance.yaml` and print counts only. Needs the Mirror and the Verdict |
| `ledger [--run ID]` | Every claim with its status, plus counts |
| `receipt --artifact NAME [--run ID]` | The failure receipt: culprit claim, its chain, and a stop/continue menu |
| `resume [--stale 20m]` | Reclaim the newest unfinished run whose lock is stale |
| `close [--run ID]` | Stop and retire a run. Always allowed |

Every command takes `--project DIR` (the default is the current directory). Without
`--run`, a command uses the newest run, falling back to the registry.

### Writing a Mirror and a Verdict

[`templates/mirror.md`](templates/mirror.md) and
[`templates/verdict.md`](templates/verdict.md) are the blank pages an agent fills in.
They carry an `<!-- proofdeck:unfilled -->` marker, and a page that still has it cannot
be approved. A Verdict must state exactly one honest read under `## Honest read`
(`PROVEN`, `PLAUSIBLE` or `FANTASY`) and 1–3 numbered options under `## Options`.
[`packs/_demo/mirror.md`](packs/_demo/mirror.md) and
[`packs/_demo/verdict.md`](packs/_demo/verdict.md) are filled-in examples.

### Acceptance checks & path tokens

`acceptance.yaml` holds two kinds of check. A **literal** check runs a `cmd` and compares
`expect.exit_code` / `expect.stdout_contains`. An **evaluator** check runs a pack-owned
script, pinned by `evaluator_sha256`, against an artifact the grader produces itself.
Checks run with the blackboard as the working directory. They must never contain a
machine-specific path, so two tokens are expanded at grade time:

| Token | Expands to | Use it for |
|---|---|---|
| `<ROOT>` | the absolute project root (`--project`) | files in the project that sit outside the blackboard |
| `<PACK>` | the resolved absolute pack directory (`--pack`) | the pack's own held-out files, which must never be copied into a blackboard |

Each token is expanded throughout the check (`cmd`, `inputs`, and the `mutation`
binding). A token whose value was not supplied refuses the grade, and so does any
unknown `<UPPERCASE>` token, so a typo never becomes a literal filename. See
[`packs/_demo/acceptance.yaml`](packs/_demo/acceptance.yaml) for a worked example.

## Design documents

- [`CONTRACT.md`](CONTRACT.md) is the frozen public API of every module and the shape of
  every artifact, including the operator gates. It is also the literal build contract
  Proofdeck was written against: parallel coding agents each owned one module, under
  the same discipline Proofdeck enforces. It is kept verbatim on purpose.
- [`docs/atlas/SYSTEM.md`](docs/atlas/SYSTEM.md) covers the system definition, the
  locked decisions and a walkthrough of each structure.
- [`docs/slides/index.html`](docs/slides/index.html) explains the whole system in plain
  English for non-technical operators.
- [`verify/README.md`](verify/README.md) lists what each of the 11 judge scenarios
  proves.

## Status & roadmap

**v0.1.0 — alpha.** It works end to end and is tested, but it is young. Expect sharp
edges.

Known limitations, stated plainly:

- **Code makes sure you are asked. It cannot make sure the agent understood you.**
  The gates guarantee that nothing proceeds without your sign-off on the exact text you
  read. Whether that text truly captures what you meant is still your judgment, which
  is why the Mirror is written for you in plain words.
- **The operator still works in a terminal.** The pages are plain language, but today
  you read and approve them with CLI commands. A friendlier surface is on the roadmap.
- **No agent loop included.** Proofdeck is the control plane that agents and
  orchestrators call: it holds the state, the gates and the receipts. It does not run or
  prompt models.
- **Protection by convention plus guards, not by the OS.** An agent with full
  filesystem access could read `packs/*/heldout/` or edit `state.json`. The guards make
  that detectable and refuse what they can: hash-pinned evaluators and approvals,
  held-out leak checks, and a judge that tries these attacks. Real isolation needs a
  sandboxed builder.
- **Source install only.** `templates/` is not packaged into the wheel yet.
- **Developed and tested mainly on Windows.** CI on Linux and macOS is next.

Roadmap:

- [ ] CI matrix (Linux / macOS / Windows, Python 3.11–3.13)
- [ ] Ship `templates/` inside the package and publish to PyPI
- [ ] A reference orchestrator adapter that shows an agent loop driving a run, Mirror
      first
- [ ] A friendlier operator surface for the Mirror and Verdict (a local web page or chat)
- [ ] `proofdeck init-pack` scaffolding and a pack-authoring guide
- [ ] Filesystem-level isolation for held-out sets and run state
- [ ] Self-host the fonts used by the docs (they load Google Fonts today)

## Contributing

Issues and PRs are welcome. Before you open a PR, run both suites:
`python -m pytest` and `python verify/j_run.py`. If you change a public name, update
`CONTRACT.md` in the same PR.

## License

[MIT](LICENSE) © 2026 Anferny
