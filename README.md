# Lyzr FDE take-home — Track A: auto-remediation from logs

An on-call assistant that **filters noise, collapses duplicate stack traces, classifies the real incident, and picks a remediation from a fixed approved set**. The demo is not the test. The test is the harness.

| Deliverable | Where |
|---|---|
| Part 1 scoping note (one page) | [docs/PART1_SCOPING_NOTE.md](docs/PART1_SCOPING_NOTE.md) |
| Optimization write-up | [docs/OPTIMIZATION_WRITEUP.md](docs/OPTIMIZATION_WRITEUP.md) |
| Moving target (1.5s p95) | [docs/MOVING_TARGET.md](docs/MOVING_TARGET.md) |
| Validation / live re-run | [docs/VALIDATION.md](docs/VALIDATION.md) |
| Studio prompts | [prompts/](prompts/) |
| Benchmark harness | [harness/run_benchmark.py](harness/run_benchmark.py) |
| Dataset | `python scripts/generate_dataset.py` → [data/track_a_logs.csv](data/track_a_logs.csv) |

## Why Track A

The corpus is ~95% repetition and noise. One LLM call per line is both wrong and expensive. Dedup + a cheap noise gate is the production design; the Studio agent only sees **unique, ambiguous, or real** clusters.

## Architecture

```
455 events
    │
    ├─ normalize (strip ids/timestamps) → fingerprint → cluster
    │
    ├─ cheap path (no model): INFO health, 200s, deprecation, successful retries
    │         → category=noise, remediation=no_action
    │
    └─ one Lyzr Agent Studio call per remaining cluster (gpt-4o-mini, JSON, temp 0)
              → closed-set {category, root_cause, remediation}
              → if remediation ∉ catalog or confidence < 0.7 → human_review
              → fan-out diagnosis to every event in the cluster
```

Naive baseline (the other column in the table): **gpt-4o, one call per raw line, no dedup, no catalog, memory on.** Same harness, same labeled eval, so the delta is real.

## Studio features — on vs off

| Feature | Naive | Optimized | Earns its keep? |
|---|---|---|---|
| Structured output | informal JSON | **on** | Yes — canonical labels |
| Memory | on | **off** | No — leaks state, adds tokens |
| Reflection | effectively on (CoT prompt) | **off** | No — blows p95 |
| Knowledge Base | off | **off** (catalog inlined) | Not for 12 rows; file ready if it grows |
| Groundedness module | off | **harness validator** | Same guarantee, no extra credits |
| Orchestration | off | **off** | Router is in process, not a second agent |

## Quick start (submit path)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# set LYZR_API_KEY, LYZR_USER_ID, and the two agent ids from docs/AGENTS.md

python scripts/generate_dataset.py
python harness/smoke_test.py --offline
python harness/smoke_test.py
```

`smoke_test.py --offline` must print **SMOKE PASS** and rewrite [docs/RESULTS_TABLE.md](docs/RESULTS_TABLE.md). The live command also checks the Studio agent (needs credits).

Full validation: [docs/VALIDATION.md](docs/VALIDATION.md). Submit checklist: [docs/SUBMISSION.md](docs/SUBMISSION.md).

## Targets

| Dimension | Target | How we hit it |
|---|---|---|
| Scale | Full ~455 in one run; story at 50k/day | Clustering + fingerprint cache; queue for new signatures |
| Accuracy | Macro-F1 ≥ 0.85 category; ≥ 0.80 root-cause; 0 free-form | Closed-set prompt + post-validator |
| Latency | p95 <= 6s / new fingerprint (Studio floor ~4.4-5.5s) | measured hop; cheap-path and fan-out for the rest |
| Cost | ≥ 50% vs naive | ~16 LLM calls vs 455, plus mini vs 4o |

## Agent link

After provisioning, see `results/agent.json` → `studio_optimized_url`.

**Live optimized agent:** https://studio.lyzr.ai/agent/6a843b5ad108a5519f0e0b47

**Live results:** [docs/RESULTS_TABLE.md](docs/RESULTS_TABLE.md) · [docs/LIVE_RESULTS.md](docs/LIVE_RESULTS.md)

Smoke: `python harness/smoke_test.py` (last run: PASS, exact GT match, 4.4s). Full naive 455-call column needs Studio credits (last attempt 402).
