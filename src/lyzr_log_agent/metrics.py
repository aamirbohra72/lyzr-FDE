"""Accuracy, latency, cost, throughput — the four numbers the assignment grades."""

from __future__ import annotations

from collections import defaultdict
from math import ceil
from typing import Iterable

from .schemas import EventResult


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    k = max(0, min(len(xs) - 1, ceil(p / 100 * len(xs)) - 1))
    return xs[k]


def _f1(y_true: list[str], y_pred: list[str]) -> float:
    labels = sorted(set(y_true) | set(y_pred))
    f1s = []
    for lab in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lab and p == lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(0.0 if prec + rec == 0 else 2 * prec * rec / (prec + rec))
    return sum(f1s) / len(f1s) if f1s else 0.0


def evaluate(
    events: list[dict],
    results: list[EventResult],
    *,
    wall_clock_s: float,
) -> dict:
    by_id = {r.event_id: r for r in results}
    labeled = [e for e in events if str(e.get("is_labeled", "")).lower() == "yes"]
    noise = [e for e in events if str(e.get("is_noise", "")).lower() == "yes"]

    y_cat_t = [e["gt_category"] for e in labeled]
    y_cat_p = [by_id[e["event_id"]].diagnosis.category for e in labeled]
    y_rc_t = [e["gt_root_cause"] for e in labeled]
    y_rc_p = [by_id[e["event_id"]].diagnosis.root_cause for e in labeled]
    y_rem_t = [e["gt_remediation"] for e in labeled]
    y_rem_p = [by_id[e["event_id"]].diagnosis.remediation for e in labeled]

    cat_f1 = _f1(y_cat_t, y_cat_p)
    rc_acc = sum(t == p for t, p in zip(y_rc_t, y_rc_p)) / len(labeled) if labeled else 0.0
    rem_acc = sum(t == p for t, p in zip(y_rem_t, y_rem_p)) / len(labeled) if labeled else 0.0

    approved = {r.diagnosis.remediation for r in results}
    from .catalog import remediations

    freeform = len(approved - set(remediations()))

    false_esc = 0
    for e in noise:
        d = by_id[e["event_id"]].diagnosis
        if d.is_incident or d.remediation not in {"no_action", "human_review"}:
            false_esc += 1
    false_esc_rate = false_esc / len(noise) if noise else 0.0

    # Latency: per escalated event (the SLO), and per all tasks.
    esc = [r for r in results if r.diagnosis.is_incident]
    lat_all = [r.latency_ms for r in results]
    lat_esc = [r.latency_ms for r in esc] or lat_all

    total_tokens = sum(r.prompt_tokens + r.completion_tokens for r in results)
    total_cost = sum(r.cost_usd for r in results)
    llm_calls = sum(r.llm_calls for r in results)
    n = len(results) or 1
    throughput = (len(results) / wall_clock_s) * 60 if wall_clock_s > 0 else 0.0

    path_counts = defaultdict(int)
    for r in results:
        path_counts[r.path] += 1

    return {
        "n_events": len(results),
        "n_labeled": len(labeled),
        "n_noise": len(noise),
        "n_escalated": len(esc),
        "n_llm_calls": llm_calls,
        "n_clusters": len({r.cluster_id for r in results}),
        "accuracy_category_macro_f1": round(cat_f1, 4),
        "accuracy_root_cause": round(rc_acc, 4),
        "accuracy_remediation": round(rem_acc, 4),
        "freeform_remediation_count": freeform,
        "false_escalation_rate": round(false_esc_rate, 4),
        "p50_latency_ms_all": round(percentile(lat_all, 50), 1),
        "p95_latency_ms_all": round(percentile(lat_all, 95), 1),
        "p50_latency_ms_escalated": round(percentile(lat_esc, 50), 1),
        "p95_latency_ms_escalated": round(percentile(lat_esc, 95), 1),
        "tokens_total": total_tokens,
        "tokens_per_task": round(total_tokens / n, 2),
        "cost_total_usd": round(total_cost, 6),
        "cost_per_task_usd": round(total_cost / n, 8),
        "wall_clock_s": round(wall_clock_s, 3),
        "throughput_tasks_per_min": round(throughput, 2),
        "path_counts": dict(path_counts),
    }


def delta(naive: dict, opt: dict) -> dict:
    keys = [
        "accuracy_category_macro_f1",
        "accuracy_root_cause",
        "false_escalation_rate",
        "p50_latency_ms_escalated",
        "p95_latency_ms_escalated",
        "tokens_per_task",
        "cost_per_task_usd",
        "cost_total_usd",
        "throughput_tasks_per_min",
        "n_llm_calls",
    ]
    out = {}
    for k in keys:
        a, b = naive[k], opt[k]
        if isinstance(a, (int, float)) and a != 0:
            out[k] = {"naive": a, "optimized": b, "abs": round(b - a, 6), "pct": round((b - a) / a * 100, 1)}
        else:
            out[k] = {"naive": a, "optimized": b, "abs": (b - a) if isinstance(a, (int, float)) else None, "pct": None}
    if naive["cost_total_usd"]:
        out["cost_cut_pct"] = round(100 * (1 - opt["cost_total_usd"] / naive["cost_total_usd"]), 1)
    else:
        out["cost_cut_pct"] = None
    return out


def render_table(naive: dict, opt: dict, dlt: dict) -> str:
    def fmt(n, o, extra=""):
        return f"{n} | {o} | {extra}"

    cost_cut = dlt.get("cost_cut_pct")
    cost_cut_s = f"−{cost_cut}%" if cost_cut is not None else "n/a (local provider has $0)"
    rows = [
        ("Accuracy (category macro-F1)", naive["accuracy_category_macro_f1"], opt["accuracy_category_macro_f1"]),
        ("Accuracy (root-cause)", naive["accuracy_root_cause"], opt["accuracy_root_cause"]),
        ("Accuracy (remediation)", naive["accuracy_remediation"], opt["accuracy_remediation"]),
        ("False-escalation rate", naive["false_escalation_rate"], opt["false_escalation_rate"]),
        ("Free-form remediations", naive["freeform_remediation_count"], opt["freeform_remediation_count"]),
        ("p50 latency / escalated (ms)", naive["p50_latency_ms_escalated"], opt["p50_latency_ms_escalated"]),
        ("p95 latency / escalated (ms)", naive["p95_latency_ms_escalated"], opt["p95_latency_ms_escalated"]),
        ("Tokens per task", naive["tokens_per_task"], opt["tokens_per_task"]),
        ("Cost per task (USD)", naive["cost_per_task_usd"], opt["cost_per_task_usd"]),
        ("Cost full batch (USD)", naive["cost_total_usd"], opt["cost_total_usd"]),
        ("Throughput (tasks/min)", naive["throughput_tasks_per_min"], opt["throughput_tasks_per_min"]),
        ("LLM calls (full batch)", naive["n_llm_calls"], opt["n_llm_calls"]),
        ("Wall-clock (s)", naive["wall_clock_s"], opt["wall_clock_s"]),
    ]
    lines = [
        "| Metric | Naive baseline | Optimized build | Delta |",
        "|---|---|---|---|",
    ]
    for name, n, o in rows:
        if isinstance(n, float) and isinstance(o, float) and n != 0:
            pct = (o - n) / n * 100
            extra = f"{o-n:+.4g} ({pct:+.1f}%)"
        else:
            extra = f"{o-n:+}" if isinstance(n, (int, float)) else ""
        lines.append(f"| {name} | {n} | {o} | {extra} |")
    lines.append(f"| Cost cut vs naive |  |  | {cost_cut_s} |")
    return "\n".join(lines)
