#!/usr/bin/env python3
"""Check an inspectable plan cannot hang forever or blow its time budget.

An approved plan is only trustworthy if every step is bounded in time.
This checker reads a plan JSON and verifies, before execution:

- every automated step declares a positive ``timeout_seconds``;
- retries are bounded (no ``"unlimited"`` / negative / missing cap on a
  retrying step) and the worst case of a step
  ``timeout * (retries + 1) + backoff * retries`` is computed, not guessed;
- the sum of worst cases fits the plan's total budget
  (``--max-total-seconds``, default 3600), so the plan cannot quietly
  run for hours;
- a single step timeout above ``--max-step-seconds`` (default 900) is
  flagged, and blocked outright on irreversible steps, where a long
  silent wait hides whether the effect already happened;
- polling is sane: ``poll_interval_seconds`` must be at least 1s (no
  hammering) and shorter than the step timeout (otherwise the first
  poll can never happen);
- human-wait steps (``wait_for: "human"``) carry an
  ``approval_expiry_seconds`` so an approval cannot be acted on stale,
  days later.

Verdicts: WITHIN_BUDGET (exit 0), REVIEW (warnings only, exit 1),
OVER_BUDGET (blockers, exit 2). Usage / IO errors exit 3.

Plan format:
    {"name": "...", "steps": [
        {"id": "s1", "action": "fetch records", "timeout_seconds": 60,
         "retries": 2, "retry_backoff_seconds": 5},
        {"id": "s2", "action": "await approval", "wait_for": "human",
         "approval_expiry_seconds": 86400},
        {"id": "s3", "action": "send receipts", "irreversible": true,
         "timeout_seconds": 120, "poll_interval_seconds": 10}
    ]}
"""
import argparse
import json
import sys


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def worst_case(step):
    """Worst-case seconds for one automated step, or None if unbounded."""
    timeout = step.get("timeout_seconds")
    if not is_number(timeout) or timeout <= 0:
        return None
    retries = step.get("retries", 0)
    if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
        return None
    backoff = step.get("retry_backoff_seconds", 0)
    if not is_number(backoff) or backoff < 0:
        backoff = 0
    return timeout * (retries + 1) + backoff * retries


def check_plan(plan, max_total_seconds=3600, max_step_seconds=900):
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        return {"verdict": "OVER_BUDGET",
                "blockers": ["plan has no steps"],
                "warnings": [], "worst_case_total_seconds": None,
                "per_step": {}}

    blockers, warnings, per_step = [], [], {}
    total = 0
    bounded = True

    for step in steps:
        sid = step.get("id", "<unnamed>")
        if step.get("wait_for") == "human":
            expiry = step.get("approval_expiry_seconds")
            if not is_number(expiry) or expiry <= 0:
                warnings.append(
                    f"{sid}: human wait has no approval_expiry_seconds; "
                    "a stale approval could be acted on much later")
            per_step[sid] = None
            continue

        timeout = step.get("timeout_seconds")
        if not is_number(timeout) or timeout <= 0:
            blockers.append(f"{sid}: missing or non-positive timeout_seconds; "
                            "step can hang forever")
            bounded = False
            per_step[sid] = None
            continue

        retries = step.get("retries", 0)
        if retries == "unlimited" or (is_number(retries) and retries < 0):
            blockers.append(f"{sid}: unbounded retries; worst case is infinite")
            bounded = False
            per_step[sid] = None
            continue
        if not isinstance(retries, int) or isinstance(retries, bool):
            blockers.append(f"{sid}: retries must be a non-negative integer")
            bounded = False
            per_step[sid] = None
            continue

        if timeout > max_step_seconds:
            msg = (f"{sid}: timeout {timeout:g}s exceeds max step "
                   f"{max_step_seconds:g}s")
            if step.get("irreversible"):
                blockers.append(msg + " on an irreversible step; a long "
                                "silent wait hides whether it already happened")
            else:
                warnings.append(msg)

        poll = step.get("poll_interval_seconds")
        if poll is not None:
            if not is_number(poll) or poll < 1:
                warnings.append(f"{sid}: poll_interval_seconds {poll!r} "
                                "hammers the dependency; use at least 1s")
            elif poll >= timeout:
                warnings.append(f"{sid}: poll interval {poll:g}s is not "
                                f"shorter than timeout {timeout:g}s; "
                                "the first poll can never happen")

        wc = worst_case(step)
        per_step[sid] = wc
        if wc is None:
            bounded = False
        else:
            total += wc

    if bounded and total > max_total_seconds:
        blockers.append(
            f"worst-case total {total:g}s exceeds budget "
            f"{max_total_seconds:g}s")

    verdict = ("OVER_BUDGET" if blockers
               else "REVIEW" if warnings else "WITHIN_BUDGET")
    return {"verdict": verdict, "blockers": blockers, "warnings": warnings,
            "worst_case_total_seconds": total if bounded else None,
            "per_step": per_step}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", help="path to plan JSON")
    parser.add_argument("--max-total-seconds", type=float, default=3600)
    parser.add_argument("--max-step-seconds", type=float, default=900)
    parser.add_argument("--json", action="store_true", help="JSON report")
    args = parser.parse_args(argv)

    try:
        with open(args.plan, encoding="utf-8") as fh:
            plan = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read plan: {exc}", file=sys.stderr)
        return 3

    result = check_plan(plan, args.max_total_seconds, args.max_step_seconds)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        total = result["worst_case_total_seconds"]
        print(f"verdict: {result['verdict']}")
        print("worst-case total: "
              + (f"{total:g}s" if total is not None else "unbounded"))
        for sid, wc in result["per_step"].items():
            print(f"  {sid}: " + (f"{wc:g}s" if wc is not None else "-"))
        for item in result["blockers"]:
            print(f"BLOCKER: {item}")
        for item in result["warnings"]:
            print(f"warning: {item}")
    return {"WITHIN_BUDGET": 0, "REVIEW": 1, "OVER_BUDGET": 2}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
