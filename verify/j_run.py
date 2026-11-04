"""Judge runner: executes all 11 adversarial scenarios against the Proofdeck control plane."""

import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import j_setup as S  # noqa: E402
import j_checks  # noqa: E402
import j_checks2  # noqa: E402

SCENARIOS = [
    j_checks.s1_honest_run,
    j_checks.s2_hardcoded_cheat_caught,
    j_checks.s3_rigged_demo_refused,
    j_checks.s4_grader_tamper_refused,
    j_checks.s5_allowlist_and_ownership,
    j_checks2.s6_budgets_stop,
    j_checks2.s7_receipt_names_claim,
    j_checks2.s8_lock_across_processes,
    j_checks2.s9_state_lifecycle,
    j_checks2.s10_sandbox_hardening,
    j_checks2.s11_operator_gates,
]


def main():
    # Details contain non-ASCII (e.g. the receipt's "→"); a cp1252 console would crash.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    S.build_fixtures()
    S.write_acceptance()
    print(f"judge workspace: {S.R}\n")
    results = []
    for fn in SCENARIOS:
        try:
            name, ok, detail = fn()
        except Exception:  # noqa: BLE001
            name = fn.__name__
            ok = False
            detail = "EXCEPTION: " + traceback.format_exc(limit=3).replace("\n", " | ")
        results.append((name, ok))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}\n         {detail}\n")
    passed = sum(1 for _, ok in results if ok)
    print(f"=== judge: {passed}/{len(results)} scenarios PASS ===")
    for name, ok in results:
        if not ok:
            print(f"  FAILED: {name}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())