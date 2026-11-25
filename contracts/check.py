"""Assembly gate for the three domains.

    python -m contracts.check            # summary
    python -m contracts.check --verbose  # full unittest output

Exit codes
    0  every domain is green: the system assembles
    1  at least one contract test failed: that domain does not fit
    2  at least one domain is still a skip: not ready to assemble yet

The distinction between 1 and 2 matters during handover: "someone broke the
contract" and "nobody has implemented this yet" need different conversations.
"""

from __future__ import annotations

import io
import sys
import unittest

from contracts import implementations
from contracts import insurance_v1, scheduling_v1

MODULES: tuple[tuple[str, str, str], ...] = (
    ("D2 insurance", insurance_v1.VERSION, "tests.contracts.test_insurance_contract"),
    ("D3 scheduling", scheduling_v1.VERSION, "tests.contracts.test_scheduling_contract"),
)


def _first_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[0] if lines else "(no reason given)"


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    verbose = "--verbose" in args

    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    print("Implementation registry")
    for domain, target in implementations.describe().items():
        print(f"  {domain:<12} {target}")
    print()

    total_cases = total_failed = total_skipped = 0
    worst = 0

    for label, version, module in MODULES:
        suite = unittest.TestLoader().loadTestsFromName(module)
        buffer = io.StringIO()
        result = unittest.TextTestRunner(stream=buffer, verbosity=2).run(suite)

        failed = len(result.failures) + len(result.errors)
        skipped = len(result.skipped)
        total_cases += result.testsRun
        total_failed += failed
        total_skipped += skipped

        if failed:
            state, worst = "FAIL", max(worst, 1)
        elif skipped:
            state, worst = "NOT READY", max(worst, 2)
        else:
            state = "OK"

        print(
            f"{label:<14} v{version:<5} {state:<10} cases={result.testsRun:<3} "
            f"failed={failed:<3} skipped={skipped}"
        )
        reasons: list[str] = []
        for _test, reason in result.skipped:
            line = _first_line(reason)
            if line not in reasons:
                reasons.append(line)
        for line in reasons:
            print(f"    -> ({skipped} cases) {line}")
        if verbose or failed:
            print(buffer.getvalue())

    print()
    print(
        f"contracts D2 v{insurance_v1.VERSION} / D3 v{scheduling_v1.VERSION} · "
        f"cases={total_cases} failed={total_failed} skipped={total_skipped}"
    )
    if worst == 0:
        print("VERDICT: green - the three domains can be assembled.")
    elif worst == 1:
        print("VERDICT: red - a domain does not honour the contract (see failures above).")
    else:
        print("VERDICT: incomplete - at least one domain is not implemented yet.")
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
