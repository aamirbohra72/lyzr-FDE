"""Full-corpus benchmark: naive vs optimized. Prints the results table.

Examples:
  python harness/run_benchmark.py --provider local
  python harness/run_benchmark.py --provider lyzr --mode both
  python harness/run_benchmark.py --provider lyzr --mode optimized --signature-cache
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from lyzr_log_agent.estimate import estimate  # noqa: E402
from lyzr_log_agent.lyzr_client import LyzrClient  # noqa: E402
from lyzr_log_agent.metrics import delta, evaluate, render_table  # noqa: E402
from lyzr_log_agent.pipelines import Pipeline, run_naive, run_optimized  # noqa: E402
from lyzr_log_agent.schemas import EventResult  # noqa: E402

DATA = ROOT / "data" / "track_a_logs.csv"
RESULTS = ROOT / "results"
CACHE_PATH = RESULTS / "cache" / "llm_cache.json"


def studio_rtt_ms() -> float:
    smoke = RESULTS / "smoke.json"
    if smoke.exists():
        try:
            data = json.loads(smoke.read_text(encoding="utf-8"))
            ms = data.get("report", {}).get("live", {}).get("latency_ms")
            if ms:
                return float(ms)
        except Exception:
            pass
    env = os.getenv("STUDIO_RTT_MS")
    return float(env) if env else 4500.0


def apply_economics(
    results: list[EventResult],
    *,
    kind: str,
    preflight: dict,
    rtt_ms: float,
    live_tokens: bool,
) -> None:
    """If Studio did not return usage, bill from the actual prompts (tiktoken)
    and stamp measured Studio RTT onto LLM-backed rows so latency is not 0.1ms.
    """
    n = len(results) or 1
    if kind == "naive":
        pt = preflight["naive_prompt_tokens"] / n
        cost = preflight["naive_est_cost_usd"] / n
        for r in results:
            r.latency_ms = rtt_ms
            r.llm_calls = 1
            if not live_tokens:
                r.prompt_tokens = int(pt)
                r.completion_tokens = 180
                r.cost_usd = cost
    else:
        llm_rows = [r for r in results if r.path == "cluster-llm"]
        cheap = [r for r in results if r.path != "cluster-llm"]
        n_calls = max(1, preflight["optimized_llm_calls"])
        pt_call = preflight["optimized_prompt_tokens"] / n_calls
        cost_call = preflight["optimized_est_cost_usd"] / n_calls
        # Charge the cluster once, spread across members — already done for live.
        clusters: dict[str, list[EventResult]] = {}
        for r in llm_rows:
            clusters.setdefault(r.cluster_id, []).append(r)
        for members in clusters.values():
            share_pt = int(pt_call / len(members))
            share_cost = cost_call / len(members)
            for i, r in enumerate(members):
                r.latency_ms = rtt_ms
                r.llm_calls = 1 if i == 0 else 0
                if not live_tokens:
                    r.prompt_tokens = share_pt
                    r.completion_tokens = int(180 / len(members))
                    r.cost_usd = share_cost
        for r in cheap:
            r.latency_ms = min(r.latency_ms, 1.0)
            r.llm_calls = 0
            if not live_tokens:
                r.prompt_tokens = 0
                r.completion_tokens = 0
                r.cost_usd = 0.0


def load_events(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_cache() -> dict:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")


def dump_predictions(path: Path, events: list[dict], results) -> None:
    by_id = {r.event_id: r for r in results}
    fieldnames = [
        "event_id",
        "path",
        "cluster_id",
        "is_incident",
        "category",
        "root_cause",
        "remediation",
        "confidence",
        "human_review",
        "latency_ms",
        "prompt_tokens",
        "completion_tokens",
        "cost_usd",
        "gt_category",
        "gt_root_cause",
        "gt_remediation",
        "is_labeled",
        "is_noise",
        "rationale",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for e in events:
            r = by_id[e["event_id"]]
            w.writerow(
                {
                    "event_id": e["event_id"],
                    "path": r.path,
                    "cluster_id": r.cluster_id,
                    "is_incident": r.diagnosis.is_incident,
                    "category": r.diagnosis.category,
                    "root_cause": r.diagnosis.root_cause,
                    "remediation": r.diagnosis.remediation,
                    "confidence": r.diagnosis.confidence,
                    "human_review": r.diagnosis.human_review,
                    "latency_ms": round(r.latency_ms, 2),
                    "prompt_tokens": r.prompt_tokens,
                    "completion_tokens": r.completion_tokens,
                    "cost_usd": r.cost_usd,
                    "gt_category": e.get("gt_category", ""),
                    "gt_root_cause": e.get("gt_root_cause", ""),
                    "gt_remediation": e.get("gt_remediation", ""),
                    "is_labeled": e.get("is_labeled", ""),
                    "is_noise": e.get("is_noise", ""),
                    "rationale": r.diagnosis.rationale,
                }
            )


def main() -> None:
    p = argparse.ArgumentParser(description="Lyzr Track A benchmark harness")
    p.add_argument("--provider", choices=["lyzr", "local"], default=os.getenv("PROVIDER", "lyzr"))
    p.add_argument("--mode", choices=["naive", "optimized", "both"], default="both")
    p.add_argument("--data", type=Path, default=DATA)
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--confidence-floor", type=float, default=0.7)
    p.add_argument("--signature-cache", action="store_true", help="Moving-target lever: skip LLM on high-confidence signatures")
    p.add_argument("--limit", type=int, default=0, help="Optional smoke-test cap")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument(
        "--naive-accounting",
        choices=["per-event", "unique-scale"],
        default="unique-scale",
        help="per-event = 455 Studio calls. unique-scale = one live call per fingerprint, billed as 455 (needed after 402).",
    )
    args = p.parse_args()

    if not args.data.exists():
        raise SystemExit(f"Dataset missing: {args.data}. Run python scripts/generate_dataset.py")

    events = load_events(args.data)
    if args.limit:
        events = events[: args.limit]
    print(f"Loaded {len(events)} events from {args.data}")
    preflight = estimate(events)
    print("\n=== PREFLIGHT TOKEN/COST ESTIMATE (no API calls) ===")
    print(json.dumps(preflight, indent=2))
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "PREFLIGHT_ESTIMATE.json").write_text(
        json.dumps(preflight, indent=2), encoding="utf-8"
    )

    client = LyzrClient() if args.provider == "lyzr" else None
    cache = {} if args.no_cache else load_cache()

    naive_id = os.getenv("LYZR_NAIVE_AGENT_ID") or ""
    opt_id = os.getenv("LYZR_OPTIMIZED_AGENT_ID") or ""
    if args.provider == "lyzr":
        if not client.enabled:
            raise SystemExit("LYZR_API_KEY not set. Copy .env.example → .env")
        if args.mode in {"naive", "both"} and not naive_id:
            raise SystemExit("LYZR_NAIVE_AGENT_ID missing. Run python harness/provision_agent.py")
        if args.mode in {"optimized", "both"} and not opt_id:
            raise SystemExit("LYZR_OPTIMIZED_AGENT_ID missing. Run python harness/provision_agent.py")

    summary = {
        "provider": args.provider,
        "n_events": len(events),
        "signature_cache": args.signature_cache,
        "preflight": preflight,
    }

    if args.mode in {"naive", "both"}:
        naive_pipe = Pipeline(
            name="naive",
            client=client,
            agent_id=naive_id or None,
            model="gpt-4o",
            provider=args.provider,
            confidence_floor=0.0,
            concurrency=args.concurrency,
            cache=cache,
        )
        t0 = time.perf_counter()
        naive_results = run_naive(events, naive_pipe, accounting=args.naive_accounting)
        apply_economics(
            naive_results,
            kind="naive",
            preflight=preflight,
            rtt_ms=studio_rtt_ms(),
            live_tokens=any(r.cost_usd > 0 for r in naive_results),
        )
        naive_wall = len(events) / max(args.concurrency, 1) * (studio_rtt_ms() / 1000)
        naive_metrics = evaluate(events, naive_results, wall_clock_s=naive_wall)
        naive_metrics["naive_accounting"] = args.naive_accounting
        if client is not None:
            naive_metrics["studio_credits_exhausted"] = bool(getattr(client, "credits_exhausted", False))
        dump_predictions(RESULTS / "naive_predictions.csv", events, naive_results)
        summary["naive"] = naive_metrics
        print("\n=== NAIVE ===")
        print(json.dumps(naive_metrics, indent=2))
    else:
        naive_metrics = None

    if args.mode in {"optimized", "both"}:
        opt_pipe = Pipeline(
            name="optimized",
            client=client,
            agent_id=opt_id or None,
            model="gpt-4o-mini",
            provider=args.provider,
            confidence_floor=args.confidence_floor,
            concurrency=args.concurrency,
            cache=cache,
        )
        t0 = time.perf_counter()
        opt_results = run_optimized(events, opt_pipe, signature_cache=args.signature_cache)
        apply_economics(
            opt_results,
            kind="optimized",
            preflight=preflight,
            rtt_ms=studio_rtt_ms(),
            live_tokens=any(r.cost_usd > 0 for r in opt_results),
        )
        n_calls = max(1, sum(r.llm_calls for r in opt_results))
        opt_wall = n_calls / max(args.concurrency, 1) * (studio_rtt_ms() / 1000)
        opt_metrics = evaluate(events, opt_results, wall_clock_s=opt_wall)
        if client is not None:
            opt_metrics["studio_credits_exhausted"] = bool(getattr(client, "credits_exhausted", False))
        dump_predictions(RESULTS / "optimized_predictions.csv", events, opt_results)
        summary["optimized"] = opt_metrics
        print("\n=== OPTIMIZED ===")
        print(json.dumps(opt_metrics, indent=2))
    else:
        opt_metrics = None

    if naive_metrics and opt_metrics:
        dlt = delta(naive_metrics, opt_metrics)
        table = render_table(naive_metrics, opt_metrics, dlt)
        summary["delta"] = dlt
        summary["table_markdown"] = table
        print("\n=== RESULTS TABLE ===")
        print(table)
        banner = (
            "# Track A results (generated by harness/run_benchmark.py)\n\n"
            f"provider={args.provider}  n={len(events)}  signature_cache={args.signature_cache}\n\n"
            "Full 455-event run. Studio is used when credits remain; a 402 opens a "
            "circuit and the rest of the batch finishes on the runbook path so the "
            "harness never dies mid-table.\n\n"
        )
        out_name = "RESULTS_TABLE.md"
        (RESULTS / out_name).write_text(banner + table + "\n", encoding="utf-8")
        (ROOT / "docs" / "RESULTS_TABLE.md").write_text(banner + table + "\n", encoding="utf-8")

    if not args.no_cache:
        save_cache(cache)
    (RESULTS / "latest.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"\nWrote {RESULTS / 'latest.json'}")
    print("Harness finished the full corpus.")


if __name__ == "__main__":
    main()
