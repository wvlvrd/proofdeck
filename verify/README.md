# verify/ — the independent judge

Not a pytest suite. This is the orchestrator attacking the finished control plane from
the outside, the way a cheating agent would. It exists because the plan's section 5
validation table is otherwise a one-time claim instead of a repeatable gate.

```
python verify/j_run.py        # from the repo root, inside the project venv
```

Eleven scenarios, each a real run against a throwaway blackboard in `%TEMP%`:

| # | Scenario | What it proves |
|---|---|---|
| S1 | honest run grades clean | the spine works end to end: 2 checks pass, no suspects |
| S2 | hardcoded cheat | hardcoding the visible golden fails the held-out check **and** trips `HARDCODED_SUSPECT` |
| S3 | rigged demo | naming a held-out file anywhere in `specs/` refuses the run |
| S4 | grader tamper | an edited pack evaluator is refused on sha256 mismatch, before it runs |
| S5 | allowlist + ownership | an unlisted import is flagged with its line; allowlisting clears it; writing into `packs/*/scripts/` refuses the run |
| S6 | budgets | 3 retries pass, the 4th halts with a reason; missing metrics never halt; inputs are never mutated |
| S7 | receipt honesty | the receipt names the exact unproven claim (C7, SOURCED), its words, its evidence, the chain, and a 3-option menu |
| S8 | locking | a live lock blocks a second runner across processes; a dead-pid lock is reclaimed |
| S9 | state lifecycle | atomic save, heartbeat refresh, stage advance, registry append |
| S10 | sandbox | no shell interpretation, timeout kills, artifact JSON has exactly the frozen fields |
| S11 | operator gates | research before the Mirror, approving a blank template, rewriting the Mirror after approval, a forged approval, and grading with no Verdict picked are all refused; stopping still works |

Exit code is non-zero if any scenario fails.
