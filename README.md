# plan-timeout-check

Check an inspectable agent plan cannot hang forever or blow its time budget,
before a human approves it.

Part of a series of small tools for trustworthy agentic AI (inspectable plans,
human-in-the-loop approval, sandboxed logged execution) built for the
BITS–RMIT joint PhD project BRJP26100123, *Building Trustworthy AI Systems
through Explainability and Human-in-the-Loop Control*.

## What it checks

- Every automated step declares a positive `timeout_seconds` — no step can
  hang forever.
- Retries are bounded; `"unlimited"` or negative retries are blockers.
- Worst case per step is computed, not guessed:
  `timeout * (retries + 1) + backoff * retries`.
- The sum of worst cases fits the total budget
  (`--max-total-seconds`, default 3600).
- A step timeout above `--max-step-seconds` (default 900) is flagged, and
  blocked on irreversible steps, where a long silent wait hides whether the
  effect already happened.
- Polling is sane: interval at least 1s, and shorter than the step timeout.
- Human-wait steps carry `approval_expiry_seconds`, so a stale approval
  cannot be acted on days later.

Verdicts: `WITHIN_BUDGET` (exit 0), `REVIEW` (exit 1), `OVER_BUDGET`
(exit 2), usage/IO error (exit 3).

## Usage

```bash
python3 plan_timeout_check.py examples/bounded-plan.json
python3 plan_timeout_check.py examples/hanging-plan.json --json
python3 -m unittest discover -s tests
```

Pure standard library, no dependencies.
