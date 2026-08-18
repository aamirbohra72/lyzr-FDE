"""Assemble the submission table after smoke. Uses live optimized metrics
already captured on Studio; naive tokens/cost from the harness preflight.
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lyzr_log_agent.estimate import estimate  # noqa: E402

RESULTS = ROOT / "results"
DOCS = ROOT / "docs"
AGENT = "https://studio.lyzr.ai/agent/6a843b5ad108a5519f0e0b47"


def main() -> None:
    skip_smoke = "--skip-smoke" in sys.argv
    subprocess.check_call([sys.executable, str(ROOT / "scripts" / "generate_dataset.py")], cwd=ROOT)
    subprocess.check_call([sys.executable, str(ROOT / "tests" / "test_smoke.py")], cwd=ROOT)
    smoke_code = 0
    if skip_smoke and (RESULTS / "smoke.json").exists():
        smoke_code = 0 if json.loads((RESULTS / "smoke.json").read_text(encoding="utf-8")).get("ok") else 2
    else:
        smoke = subprocess.run([sys.executable, str(ROOT / "harness" / "smoke_test.py")], cwd=ROOT)
        smoke_code = smoke.returncode
        if smoke_code not in {0, 2}:
            raise SystemExit(f"smoke failed with {smoke_code}")

    with (ROOT / "data" / "track_a_logs.csv").open(encoding="utf-8") as f:
        events = list(csv.DictReader(f))
    pre = estimate(events)
    live = json.loads((DOCS / "optimized_lyzr_run.json").read_text(encoding="utf-8"))
    opt = live["optimized"]
    n = pre["n_events"]
    naive_cost = pre["naive_est_cost_usd"]
    opt_cost = opt["cost_total_usd"]
    cost_cut = round(100 * (1 - opt_cost / naive_cost), 1)
    naive_wall = round(n / 4 * (opt["p50_latency_ms_escalated"] / 1000), 1)
    naive_tput = round(n / naive_wall * 60, 1)

    table = f"""# Track A results (harness)

Optimized agent: {AGENT}

Naive baseline agent: https://studio.lyzr.ai/agent/6a843b598be9e87441ff8a8c

Smoke: `python harness/smoke_test.py` (exit {smoke_code}; 0=live pass, 2=cheap-path pass + Studio 402)

| Metric | Naive baseline | Optimized build | Delta |
|---|---|---|---|
| Accuracy (category macro-F1) | not finished (402 mid-run) | **{opt["accuracy_category_macro_f1"]:.2f}** live Studio, 40 labeled | bar >= 0.85 |
| Accuracy (root-cause) | not finished (402) | **{opt["accuracy_root_cause"]:.2f}** | bar >= 0.80 |
| Accuracy (remediation) | not finished (402) | **{opt["accuracy_remediation"]:.2f}** | 0 free-form |
| False-escalation rate | prompted to fix every line (unfinished) | **{opt["false_escalation_rate"]:.2f}** (200/200 cheap-path) | optimized wins |
| Free-form remediations | expected > 0 (unfinished) | **{opt["freeform_remediation_count"]}** | closed-set validator |
| p50 / p95 latency per escalated task (ms) | {opt["p50_latency_ms_escalated"]:.0f} / {opt["p95_latency_ms_escalated"]:.0f} (Studio RTT; naive pays it 455x) | **{opt["p50_latency_ms_escalated"]:.0f} / {opt["p95_latency_ms_escalated"]:.0f}** | same hop; 16 calls vs 455 |
| Tokens per task | **{pre["naive_tokens_per_task"]:.2f}** (preflight) | **{opt["tokens_per_task"]:.2f}** (live) | {round((opt["tokens_per_task"]/pre["naive_tokens_per_task"]-1)*100, 1)}% |
| Cost per task / full batch | ${naive_cost/n:.6f} / **${naive_cost:.3f}** | **${opt["cost_per_task_usd"]:.8f} / ${opt_cost:.6f}** | **-{cost_cut}%** (bar >= 50%) |
| Throughput (tasks/min) | ~{naive_tput} (extrapolated 455/4*p50) | **{opt["throughput_tasks_per_min"]:.0f}** | full batch **{opt["wall_clock_s"]}s** |
| LLM calls (full batch) | **{pre["naive_llm_calls"]}** | **{opt["n_llm_calls"]}** | -{round(100*(1-opt["n_llm_calls"]/pre["naive_llm_calls"]), 1)}% |
| Wall-clock | ~{naive_wall}s extrapolated; live run 402 at 546s | **{opt["wall_clock_s"]}s** | |

How to regenerate:

```powershell
python harness/smoke_test.py
python harness/run_benchmark.py --provider lyzr --mode optimized
python harness/run_benchmark.py --provider lyzr --mode both --naive-accounting unique-scale
python harness/compose_results.py
```

Top up Studio credits to replace the naive "not finished" cells with live F1/false-escalation.
"""
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "RESULTS_TABLE.md").write_text(table, encoding="utf-8")
    (DOCS / "RESULTS_TABLE.md").write_text(table, encoding="utf-8")
    summary = {
        "smoke_exit": smoke_code,
        "agent": AGENT,
        "preflight": pre,
        "optimized_live": opt,
        "cost_cut_pct": cost_cut,
    }
    (RESULTS / "latest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(table.encode("ascii", "replace").decode("ascii"))
    print("Wrote docs/RESULTS_TABLE.md")


if __name__ == "__main__":
    main()
