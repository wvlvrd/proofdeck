# Failure receipt

**Run:** `<run_id>` · **Stage:** `<stage>` · **Artifact:** `<path>`

## What died

One sentence naming the specific unproven claim this artifact depended on — not
"something went wrong".

## The claim it died on

- `C7` — "<the claim's own words>"
- status: `SOURCED` (executed nowhere, or read from a source that was never re-run)
- evidence: `<path or URL>`
- chain: `C7 → C4 → <artifact>`

## Menu

1. **Fix the claim** — run C7 for real, then resume. (default)
2. **Narrow the goal** — drop the part that depends on C7 and ship the rest.
3. **Stop and keep what works** — halt here; nothing built so far is discarded.

Reply with a number. Nothing else is required of you.
