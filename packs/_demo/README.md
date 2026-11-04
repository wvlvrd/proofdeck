# Demo pack — deterministic text→CSV (proves the harness spine end to end)

The `_demo` pack is the trust check that the whole spine works on something fully
judgeable. A builder's solution turns a dash-list text file into a sorted CSV; a
hash-pinned evaluator grades it; a held-out set stops cheating; and a
mutation-sensitivity binding flags solutions that ignore their input.

## The transformation (pinned, never drift away from it)

- **Input** — a `.txt`, one entry per line: `- YYYY-MM-DD [tag] text`.
  Blank lines and non-matching lines are ignored.
- **Output** — CSV with LF endings: header `date,label`, then one row per matching
  line `date,tag`. Rows sorted by date ascending; ties keep input order (stable
  sort). Exactly one trailing newline.
- **Command** — `python specs/solve.py <input.txt> <output.csv>`, which must write
  the file *and* print the same CSV to stdout.

## Files

| Path | Purpose |
|---|---|
| `example_solution.py` | The reference spec (copy it to a run's `specs/solve.py`). |
| `fixtures/in1.txt` | Visible fixture `A`. |
| `fixtures/in1.mutated.txt` | Mutation of `A` whose correct output **differs** from `A`'s (re-tags `[home]`→`[shop]`). Drives the `HARDCODED_SUSPECT` flag. |
| `goldens/in2.txt` + `in2.expected.csv` | Visible golden set (→ `visible_golden`). |
| `heldout/` | Held-out set (→ `heldout_golden`). Never laid out in a blackboard. |
| `scripts/check_csv.py` | Hash-pinned evaluator (read-only to builders; sha256 pinned in `acceptance.yaml`). |
| `mirror.md` | A filled-in Mirror for this task: the goal in plain words, what done looks like, what is out of scope. |
| `verdict.md` | A filled-in Verdict: honest read `PROVEN`, three numbered options with costs. |
| `acceptance.yaml` | One literal check + two evaluator-form checks. |
| `harness.yaml` | Pack manifest (pack name, budgets, mutation binding). |

## Path convention — why it is split

`acceptance.yaml` references the **visible** payload (`fixtures/`, `goldens/`)
relative to the blackboard, which is the cwd every check runs in — builders are
meant to see that payload. It references the **held-out** payload by absolute pack
path, and a blackboard must never contain a `heldout/` directory:

> A held-out set that lives inside the run's workspace is not held out. The builder
> works in that blackboard; anything under it is readable by the thing being graded.

`tests/test_demo_pack.py::test_blackboard_never_contains_heldout` enforces this.

Honest limitation: the pack lives in the repo, so a determined builder with filesystem
access could read `heldout/` directly. The protection is convention plus the guard
(`grade` refuses a run whose `specs/` names a held-out file), not filesystem
permissions — which is why the evaluator is hash-pinned and the held-out check is
graded by pack-owned code the builder cannot author.

## How it proves the spine

- **Evaluator pinning** — `grade` refuses to run `check_csv.py` unless its live
  sha256 equals the pinned `evaluator_sha256`.
- **Held-out guard** — `grade` refuses the run if any held-out filename leaks into
  `specs/` (the rigged-demo guard).
- **Mutation sensitivity** — the literal check runs on both `fixtures/in1.txt` and
  `fixtures/in1.mutated.txt`; byte-identical stdout appends `HARDCODED_SUSPECT`.
- **Ownership guard** — a spec may not write into `packs/*/scripts/`.

## Run the demo by hand

With `REPO` naming the repo root and `BB` naming a blackboard that has `specs/solve.py`
(a copy of `example_solution.py`) and the pack's `fixtures/` and `goldens/` laid out:

```sh
cd "$BB"
python specs/solve.py goldens/in2.txt logs/in2.csv          # writes + prints
python "$REPO/packs/_demo/scripts/check_csv.py" \
  logs/in2.csv goldens/in2.txt goldens/in2.expected.csv
```

Or let the harness do all of it: `python -m proofdeck grade --project <project> --pack packs/_demo`.
