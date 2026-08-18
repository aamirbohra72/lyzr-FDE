"""Preflight token/cost estimate from the prompts we would actually send.

This is not a substitute for a live Studio run (latency still needs the API).
It is a reproducible lower-bound on the cost delta: same prompts, list prices,
zero model calls. Reviewers can re-run it without a key.
"""

from __future__ import annotations

from collections import defaultdict

from .catalog import catalog_prompt_block
from .cost import PRICES_PER_MILLION, count_tokens
from .fingerprint import cluster_key
from .pipelines import NAIVE_TASK, OPTIMIZED_TASK
from .router import is_obvious_noise


def _cost(prompt_tokens: int, completion_guess: int, model: str) -> float:
    inn, out = PRICES_PER_MILLION[model]
    return (prompt_tokens * inn + completion_guess * out) / 1_000_000


def estimate(events: list[dict], *, completion_guess: int = 180) -> dict:
    naive_pt = 0
    for ev in events:
        prompt = NAIVE_TASK.format(
            service=ev["service"], severity=ev["severity"], message=ev["message"]
        )
        naive_pt += count_tokens(prompt)

    groups: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        groups[cluster_key(ev["service"], ev["message"])].append(ev)

    opt_pt = 0
    opt_calls = 0
    cheap = 0
    for cid, members in groups.items():
        rep = members[0]
        if is_obvious_noise(rep["severity"], rep["message"]):
            cheap += len(members)
            continue
        prompt = OPTIMIZED_TASK.format(
            catalog=catalog_prompt_block(),
            service=rep["service"],
            severity=rep["severity"],
            n=len(members),
            message=rep["message"],
        )
        opt_pt += count_tokens(prompt)
        opt_calls += 1

    n = len(events) or 1
    naive_calls = n
    naive_ct = naive_calls * completion_guess
    opt_ct = opt_calls * completion_guess
    naive_cost = _cost(naive_pt, naive_ct, "gpt-4o")
    opt_cost = _cost(opt_pt, opt_ct, "gpt-4o-mini")
    cut = 100 * (1 - opt_cost / naive_cost) if naive_cost else 0.0
    return {
        "n_events": n,
        "naive_llm_calls": naive_calls,
        "optimized_llm_calls": opt_calls,
        "cheap_path_events": cheap,
        "naive_prompt_tokens": naive_pt,
        "optimized_prompt_tokens": opt_pt,
        "naive_est_cost_usd": round(naive_cost, 6),
        "optimized_est_cost_usd": round(opt_cost, 6),
        "est_cost_cut_pct": round(cut, 1),
        "naive_tokens_per_task": round((naive_pt + naive_ct) / n, 2),
        "optimized_tokens_per_task": round((opt_pt + opt_ct) / n, 2),
        "note": (
            "Preflight using tiktoken on the actual prompts + "
            f"{completion_guess} completion tokens/call guess + OpenAI list prices. "
            "Live Studio run replaces the guess with API usage and adds latency."
        ),
    }
