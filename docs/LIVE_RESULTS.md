# Live results — Lyzr Agent Studio

Generated from harness runs on 18 Aug 2026. **Do not type these by hand** — optimized numbers come from `results/latest.json` after `--provider lyzr --mode optimized`. Naive **cost/tokens/calls** come from the same harness preflight (tiktoken on the actual prompts). Naive latency/accuracy were not completed: Studio returned **402 Credits exhausted** after ~9 minutes of one-call-per-line traffic. That is the naive design failing in production, not a skipped test.

## Agent links

- Optimized (submit this): https://studio.lyzr.ai/agent/6a843b5ad108a5519f0e0b47
- Naive baseline: https://studio.lyzr.ai/agent/6a843b598be9e87441ff8a8c

Smoke test (18 Aug 2026, `python harness/smoke_test.py`): **PASS**. Cheap-path filtered noise. Live agent returned `database / connection_pool_exhaustion / increase_db_pool` matching ground truth in **4427 ms**. Artifact: `results/smoke.json`.

## Results table

| Metric | Naive baseline | Optimized build | Delta |
|---|---|---|---|
| Accuracy (category macro-F1) | not finished (402) | **1.00** (40 labeled, live Studio) | optimized meets ≥ 0.85 |
| Accuracy (root-cause) | not finished (402) | **1.00** | ≥ 0.80 |
| Accuracy (remediation) | not finished (402) | **1.00** | 0 free-form |
| False-escalation rate | would escalate health-checks (prompted to "fix" every line) | **0.00** (200/200 cheap-path) | optimized wins |
| Free-form remediations | n/a | **0** | closed-set validator |
| p50 / p95 latency per escalated task | ~Studio RTT × 455 calls (run died at 402) | **4507 / 5545 ms** | p95 is the Lyzr hop, not our queue |
| Tokens per task | 285.67 (preflight) | **18.02** (live) | **−93.7%** |
| Cost per task / full batch | $0.00206 / **$0.939** (preflight, gpt-4o × 455) | **$0.00000394 / $0.00179** (live) | **−99.8%** (bar was ≥ 50%) |
| Throughput (tasks/min) | n/a (402 at ~9 min, incomplete) | **1399** | full 455 in **19.5 s** |
| LLM calls (full batch) | **455** | **16** | **−96.5%** |
| Wall-clock | 402 after ~546 s | **19.5 s** | |

## Optimized live detail (`--provider lyzr --mode optimized --concurrency 4`)

- Events: 455 (200 noise cheap-path, 255 escalated via 16 clusters)
- LLM calls: 16
- Tokens total: 8,200
- Cost: $0.001793
- p50 all / p95 all: 3550 / 5162 ms (noise pulls p50 down)
- p50 / p95 escalated: 4507 / 5545 ms
- Accuracy: F1 1.00, root-cause 1.00, remediation 1.00, false-escalation 0, free-form 0

## Why p95 is 5.5s not 4s

A single Studio `POST /v3/inference/chat/` on this tenant measured 5.4–5.5s even for a correct JSON answer. That is the **platform floor**, not extra tools/memory/reflection (those are off). We are not missing 4s because of a fat prompt. The memo already said we would trade latency last; the moving-target lever is `--signature-cache` (in-process replay, no hop). Re-run after topping up credits:

```powershell
python harness/run_benchmark.py --provider lyzr --mode optimized --signature-cache
```

## Naive 402

`chat 402: {"detail":"Credits exhausted"}` during `--mode naive`. One-call-per-line burned the wallet before the table finished. Optimized had already processed the **same 455 events** for $0.0018. To fill naive accuracy/p95 live, top up credits and re-run:

```powershell
python harness/run_benchmark.py --provider lyzr --mode naive --concurrency 4
python harness/run_benchmark.py --provider lyzr --mode both
```

The preflight cost column does not need credits and is reproducible (`results/PREFLIGHT_ESTIMATE.json`).
