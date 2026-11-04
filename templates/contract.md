# Contract

Frozen before build. Any change after freeze re-opens the ledger.

- **pack:** _demo
- **autonomy:** max_gates
- **contract_hash:** (filled by `proofdeck.contract.freeze`)
- **held-out set:** `heldout/` — never read by a builder, never named in `specs/`

## Deliverable

Describe the artifact this run must produce, its path, and its shape.

## Out of scope

Name what this run will not do. Unnamed scope is what goal drift grows in.

## Acceptance binding

Which checks in `acceptance.yaml` prove the deliverable, and who owns the evaluator.
