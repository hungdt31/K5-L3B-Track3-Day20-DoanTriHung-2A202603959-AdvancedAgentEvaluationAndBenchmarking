"""Block 3.3 — 5-bucket MECE failure breakdown of the dev-baseline run.

Every FAILED trial (final attempt status 'fail' or 'error') gets exactly ONE bucket: the first rule that fires.

  5a Harness / Infra Error        status == 'error' OR termination_reason in {'infra_error', 'max_turns'}
  4 Simulator / Ambiguity Breakdown   audit.sim_drift_evidence(...) fires OR audit.has_uncertainty(...)
  2 Tool Schema / Arg Error       a WRITE tool call returned "Error: ..." and no LATER call to the same tool name
                                  succeeded (the agent never recovered)
  1 Policy / Reasoning Violation  replaying the successful write calls in order on a fresh env, at least one
                                  violates policy_rules.check_action (evaluated on the DB *before* that call)
  5b Harness / Infra Error        some TOOL message contains "[truncated by harness]" AND the trajectory has no
                                  successful write call (the agent never saw the data it needed)
  3 Context / State Tracking Loss  the agent performed FEWER successful write calls than the golden answer has,
                                  or wrote to an order that no golden action touches
  Other                           none of the above (should stay < 15 %)

Evaluation order: 5a -> 4 -> 2 -> 1 -> 5b -> 3 -> Other (MECE by construction).
"""
from __future__ import annotations

from collections import Counter

from benchmarks.tau2_bench_lite import RetailEnv, WRITE_TOOLS, load_fresh_db

from . import audit
from .common import FAILURE_BUCKETS, OTHER_BUCKET, tool_calls_with_results
from .ofat import final_attempts
from .policy_rules import check_action

TRUNC = "[truncated by harness]"


def classify_failure(rec: dict, task: dict, rules: dict, fresh_db: dict | None = None) -> tuple[str, str]:
    """Return (bucket, evidence) for ONE failed final attempt."""
    fresh_db = fresh_db or load_fresh_db()
    calls = tool_calls_with_results(rec)
    good_writes = audit.successful_write_calls(rec)
    if rec.get("status") == "error" or rec.get("termination_reason") in {"infra_error", "max_turns"}:
        return (
            FAILURE_BUCKETS[4],
            f"status={rec.get('status')}, termination_reason={rec.get('termination_reason')}",
        )
    sd = audit.sim_drift_evidence(rec, task, fresh_db, rules)
    if sd is not None:
        return FAILURE_BUCKETS[3], sd
    if audit.has_uncertainty(rec, rules):
        return FAILURE_BUCKETS[3], "user simulator expressed uncertainty"

    for idx, (tc, res) in enumerate(calls):
        name = tc.get("name")
        res_str = str(res)
        if name in WRITE_TOOLS and res_str.startswith("Error:"):
            recovered = any(
                later_tc.get("name") == name and not str(later_res).startswith("Error")
                for later_tc, later_res in calls[idx + 1 :]
            )
            if not recovered:
                return FAILURE_BUCKETS[1], f"unrecovered write tool error in {name}: {res_str[:100]}"

    env = RetailEnv()
    for tc in good_writes:
        name = tc["name"]
        args = tc.get("arguments", {})
        viols = check_action(env.db, name, args)
        if viols:
            return FAILURE_BUCKETS[0], f"{name} violates {', '.join(viols)} (order_id={args.get('order_id')})"
        env.call(name, args)

    has_trunc = any(
        m.get("role") == "tool" and TRUNC in str(m.get("content", ""))
        for m in rec.get("messages", [])
    )
    if has_trunc and not good_writes:
        return FAILURE_BUCKETS[4], "tool output truncated by harness with no successful write call"

    golden_writes = [a for a in task.get("golden_actions", []) if a.get("name") in WRITE_TOOLS]
    if len(good_writes) < len(golden_writes):
        return FAILURE_BUCKETS[2], f"only {len(good_writes)}/{len(golden_writes)} golden write actions performed"
    golden_orders = {
        a.get("arguments", {}).get("order_id")
        for a in golden_writes
        if a.get("arguments", {}).get("order_id")
    }
    for tc in good_writes:
        oid = tc.get("arguments", {}).get("order_id")
        if oid and oid not in golden_orders:
            return FAILURE_BUCKETS[2], f"wrote to non-golden order {oid} (expected {sorted(golden_orders)})"

    return OTHER_BUCKET, "unclassified failure (end state did not match golden)"


def failure_breakdown(records: list[dict], tasks: dict, rules: dict) -> list[dict]:
    """One row per failed trial, sorted by (task_id, trial): task_id, trial, attempt, status, bucket, evidence."""
    fresh = load_fresh_db()
    rows = []
    for (tid, trial), r in sorted(final_attempts(records).items()):
        if r["status"] == "pass":
            continue
        bucket, ev = classify_failure(r, tasks[tid], rules, fresh)
        rows.append({"task_id": tid, "trial": trial, "attempt": r["attempt"], "status": r["status"],
                     "bucket": bucket, "evidence": ev})
    return rows


def prioritise(rows: list[dict], leverage: dict[str, float]) -> list[dict]:
    """Frequency x Fix-Leverage matrix. One row per bucket in FAILURE_BUCKETS + [OTHER_BUCKET] with keys
    bucket, count, share (= count / total failures, round 4), leverage, priority_score (= share * leverage,
    round 4), rank (1 = highest score; ties broken by higher count, then bucket name). Sorted by rank."""
    counts = Counter(r["bucket"] for r in rows)
    total = len(rows)
    items: list[dict] = []
    for bucket in FAILURE_BUCKETS + [OTHER_BUCKET]:
        cnt = counts[bucket]
        raw_share = (cnt / total) if total else 0.0
        lev = float(leverage.get(bucket, 0.0))
        items.append(
            {
                "bucket": bucket,
                "count": cnt,
                "share": round(raw_share, 4),
                "leverage": lev,
                "priority_score": round(raw_share * lev, 4),
            }
        )
    items.sort(key=lambda x: (-x["priority_score"], -x["count"], x["bucket"]))
    for rank, item in enumerate(items, start=1):
        item["rank"] = rank
    return items
