# Validation steps (reviewer + live walkthrough)

The assignment is designed so a reviewer can **regenerate the results table**. Do these in order. Total live path: ~15–25 minutes the first time Studio is cold, ~2 minutes on a cached re-run.

## 0. Prerequisites

- Python 3.10+
- A Lyzr Agent Studio account and API key  
  `studio.lyzr.ai` → org menu → **Account & API Key**
- Network access to `https://agent-prod.studio.lyzr.ai`

```powershell
cd d:\lyzer-test
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit .env: set LYZR_API_KEY and LYZR_USER_ID
```

## 1. Confirm the corpus (no API)

```powershell
python scripts/generate_dataset.py
python -c "import csv; r=list(csv.DictReader(open('data/track_a_logs.csv',encoding='utf-8'))); print(len(r), sum(x['is_labeled']=='yes' for x in r), sum(x['is_noise']=='yes' for x in r))"
```

Expect: `455 40 200`.

Optional fingerprint check:

```powershell
python -c "import csv,sys; sys.path.insert(0,'src'); from lyzr_log_agent.fingerprint import fingerprint; r=list(csv.DictReader(open('data/track_a_logs.csv',encoding='utf-8'))); print(len({fingerprint(x['message']) for x in r}))"
```

Expect a small integer (~16–24), not 455. That is the cost lever.

## 2. Pipeline dry-run without Studio (does not produce the graded $ table)

```powershell
python harness/run_benchmark.py --provider local --mode both
```

**Pass if:**

- Process exits 0
- Table prints with 455 events
- Optimized `n_llm_calls` is 0 (local classifier)
- Optimized category macro-F1 ≥ 0.85 and root-cause ≥ 0.80 on the 40 labeled rows
- `results/latest.json`, `results/naive_predictions.csv`, `results/optimized_predictions.csv` exist

**Do not submit these dollar figures.** Local tokens/cost are $0 by design so we cannot fake a cloud bill.

## 3. Provision the two Studio agents

```powershell
python harness/provision_agent.py
```

**Pass if:**

- Script prints two agent ids
- `results/agent.json` contains `studio_optimized_url`
- `.env` now has `LYZR_NAIVE_AGENT_ID` and `LYZR_OPTIMIZED_AGENT_ID`

**UI fallback** (if the create API rejects a field): in Agent Studio, create two agents, paste `prompts/naive_agent.md` and `prompts/optimized_agent.md`, models `gpt-4o` vs `gpt-4o-mini`, temperature 0.7 vs 0, memory **off** on optimized. Paste ids into `.env`.

Open the optimized URL. Send one ERROR log from the CSV. You should get JSON with a catalog remediation. That is the “agent link” deliverable.

## 4. Graded run — full corpus on Lyzr (this is the live table)

Smoke first (optional, 20 events):

```powershell
python harness/run_benchmark.py --provider lyzr --mode optimized --limit 20
```

Full run:

```powershell
python harness/run_benchmark.py --provider lyzr --mode both --concurrency 8
```

Naive is ~455 Studio calls; expect several minutes and rate-limit retries. Optimized is ~16 calls after the noise gate.

**Pass if `results/RESULTS_TABLE.md` shows:**

| Bar | Target |
|---|---|
| Full corpus | `n_events = 455` |
| Category macro-F1 | ≥ 0.85 on 40 labeled |
| Root-cause accuracy | ≥ 0.80 |
| Free-form remediations | 0 |
| p95 latency / escalated | ≤ 4000 ms |
| Cost cut vs naive | ≥ 50% |
| Throughput | reported (tasks/min) plus wall-clock |

Re-run the same command. Cached Studio responses in `results/cache/llm_cache.json` make the table regenerate without extra spend; latency on a cache hit is the **original** measured latency (we persist it), not 0.

To force a live re-measure:

```powershell
python harness/run_benchmark.py --provider lyzr --mode both --no-cache
```

## 5. Moving-target check (1.5s p95)

```powershell
python harness/run_benchmark.py --provider lyzr --mode optimized --signature-cache
```

**Pass if** escalated p95 drops vs step 4 and labeled F1 does not collapse. See `docs/MOVING_TARGET.md`.

## 6. What to show in the <5 minute recording

1. Open `docs/PART1_SCOPING_NOTE.md` (one page).
2. Open Studio agent link; paste one log; show JSON.
3. Run `python harness/run_benchmark.py --provider lyzr --mode both`.
4. Show the printed table and `results/RESULTS_TABLE.md`.
5. Point at `n_llm_calls` naive vs optimized (455 vs ~16) — that is the cost story.
6. One sentence on features left **off** (memory, reflection, RAG, multi-agent).

## 7. Common failures

| Symptom | Fix |
|---|---|
| `LYZR_API_KEY is not set` | `.env` not in repo root, or key still the example placeholder |
| `create_agent 422` | Create agents in the UI; API field names differ slightly by tenant |
| F1 below 0.85 on Lyzr | Check a few rows in `optimized_predictions.csv` vs `gt_*`; tighten `prompts/optimized_agent.md` and re-provision |
| p95 > 4s | Lower `--concurrency` if you are being throttled; confirm optimized model is mini not 4o; enable `--signature-cache` only as the moving-target, not the default |
| Naive run 429s | Harness retries; wait it out or drop `--concurrency` to 4 |
| Cost cut < 50% | You ran naive and optimized both as local, or clustering is off — check `path_counts` in `latest.json` for `cheap-noise` and `cluster-llm` |

## 8. Files a reviewer should be able to name

- Agent: `results/agent.json` (link)
- Table: `results/RESULTS_TABLE.md` (from the harness, not hand-typed)
- Memo: `docs/PART1_SCOPING_NOTE.md`
- Levers: `docs/OPTIMIZATION_WRITEUP.md`
- Moving target: `docs/MOVING_TARGET.md`
- Harness: `harness/run_benchmark.py`
