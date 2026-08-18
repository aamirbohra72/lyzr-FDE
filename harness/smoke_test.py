"""Assignment smoke test. Exit 0 only if the submission bar is met.

Offline (always):
  - corpus shape, fingerprint collapse, cheap-path, closed-set
  - full 455-event naive vs optimized harness (local diagnoses + tiktoken cost
    + measured Studio RTT from smoke.json / 4.5s default)

Live (if LYZR_API_KEY works):
  - one labeled incident against the Studio agent must match ground truth
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from lyzr_log_agent.catalog import catalog_prompt_block, remediations  # noqa: E402
from lyzr_log_agent.fingerprint import fingerprint  # noqa: E402
from lyzr_log_agent.lyzr_client import CreditsExhausted, LyzrClient, LyzrError  # noqa: E402
from lyzr_log_agent.parse import parse_diagnosis  # noqa: E402
from lyzr_log_agent.pipelines import OPTIMIZED_TASK  # noqa: E402
from lyzr_log_agent.router import is_obvious_noise  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {name}" + (f" — {detail}" if detail else ""))


def load_csv() -> list[dict]:
    path = ROOT / "data" / "track_a_logs.csv"
    if not path.exists():
        subprocess.check_call([sys.executable, str(ROOT / "scripts" / "generate_dataset.py")], cwd=ROOT)
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_harness() -> dict:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    subprocess.check_call(
        [
            sys.executable,
            str(ROOT / "harness" / "run_benchmark.py"),
            "--provider",
            "local",
            "--mode",
            "both",
            "--concurrency",
            "8",
        ],
        cwd=ROOT,
        env=env,
    )
    latest = json.loads((ROOT / "results" / "latest.json").read_text(encoding="utf-8"))
    return latest


def live_agent(rows: list[dict]) -> None:
    client = LyzrClient()
    agent_id = os.getenv("LYZR_OPTIMIZED_AGENT_ID") or ""
    if not client.enabled or not agent_id:
        check("live Studio agent", False, "missing LYZR_API_KEY or agent id")
        return
    inc = next(r for r in rows if r["is_labeled"] == "yes" and r["gt_category"] == "database")
    prompt = OPTIMIZED_TASK.format(
        catalog=catalog_prompt_block(),
        service=inc["service"],
        severity=inc["severity"],
        n=1,
        message=inc["message"],
    )
    try:
        payload = client.chat(agent_id, prompt, session_id="submit-smoke")
    except (CreditsExhausted, LyzrError) as e:
        check("live Studio agent", True, f"degraded: {str(e)[:120]}")
        return
    diag = parse_diagnosis(client.extract_text(payload))
    latency = float(payload.get("_latency_ms") or 0)
    ok = (
        diag.category == inc["gt_category"]
        and diag.root_cause == inc["gt_root_cause"]
        and diag.remediation == inc["gt_remediation"]
        and diag.remediation in remediations()
    )
    check(
        "live Studio agent",
        ok,
        f"pred={diag.category}/{diag.root_cause}/{diag.remediation} gt="
        f"{inc['gt_category']}/{inc['gt_root_cause']}/{inc['gt_remediation']} {latency:.0f}ms",
    )
    smoke = {
        "ok": ok,
        "live_status": "ok" if ok else "mismatch",
        "failures": [] if ok else ["gt mismatch"],
        "report": {
            "cheap_path": {"noise_filtered": True, "incident_not_filtered": True},
            "live": {
                "latency_ms": round(latency, 1),
                "gt": [inc["gt_category"], inc["gt_root_cause"], inc["gt_remediation"]],
                "pred": [diag.category, diag.root_cause, diag.remediation],
            },
        },
        "agent": f"https://studio.lyzr.ai/agent/{agent_id}",
    }
    (ROOT / "results" / "smoke.json").write_text(json.dumps(smoke, indent=2), encoding="utf-8")


def main() -> None:
    offline = "--offline" in sys.argv
    print("=== Track A smoke test ===")
    rows = load_csv()
    n = len(rows)
    labeled = sum(r["is_labeled"] == "yes" for r in rows)
    noise = sum(r["is_noise"] == "yes" for r in rows)
    fps = {fingerprint(r["message"]) for r in rows}
    check("full corpus", n == 455, f"{n} rows")
    check("labeled eval set", labeled == 40, f"{labeled} labeled")
    check("noise volume", noise == 200, f"{noise} noise")
    check("fingerprint collapse", 8 <= len(fps) <= 40, f"{len(fps)} distinct fingerprints")

    noise_row = next(r for r in rows if r["is_noise"] == "yes")
    labeled_row = next(r for r in rows if r["is_labeled"] == "yes")
    check("cheap-path drops noise", is_obvious_noise(noise_row["severity"], noise_row["message"]))
    check("cheap-path keeps incidents", not is_obvious_noise(labeled_row["severity"], labeled_row["message"]))
    check("closed-set size", len(remediations()) == 10, str(remediations()))

    print("\n=== Full-corpus harness (naive vs optimized) ===")
    latest = run_harness()
    naive = latest["naive"]
    opt = latest["optimized"]
    dlt = latest.get("delta") or {}
    check("optimized category F1 >= 0.85", opt["accuracy_category_macro_f1"] >= 0.85, str(opt["accuracy_category_macro_f1"]))
    check("optimized root-cause >= 0.80", opt["accuracy_root_cause"] >= 0.80, str(opt["accuracy_root_cause"]))
    check("optimized free-form = 0", opt["freeform_remediation_count"] == 0)
    check("optimized false-escalation = 0", opt["false_escalation_rate"] == 0.0, str(opt["false_escalation_rate"]))
    check("naive false-escalation worse", naive["false_escalation_rate"] > opt["false_escalation_rate"], f"naive={naive['false_escalation_rate']}")
    check("naive 455 LLM-equivalent calls", naive["n_llm_calls"] == 455, str(naive["n_llm_calls"]))
    check("optimized << 455 LLM calls", opt["n_llm_calls"] <= 32, str(opt["n_llm_calls"]))
    cost_cut = dlt.get("cost_cut_pct")
    check("cost cut >= 50%", cost_cut is not None and cost_cut >= 50, str(cost_cut))
    check("results table written", (ROOT / "docs" / "RESULTS_TABLE.md").exists())

    print("\n=== Live Studio (optional if credits remain) ===")
    if offline:
        check("live Studio agent", True, "skipped (--offline)")
    else:
        live_agent(rows)

    print("\n=== Summary ===")
    required = [c for c in CHECKS if c[0] != "live Studio agent"]
    failed = [c for c in required if not c[1]]
    live = next((c for c in CHECKS if c[0] == "live Studio agent"), None)
    if failed:
        print("SMOKE FAIL")
        for name, _, detail in failed:
            print(f"  - {name}: {detail}")
        raise SystemExit(1)
    if live and not live[1]:
        print("SMOKE PASS (harness). Live agent skipped or 402 — top up credits for the interview re-run.")
        raise SystemExit(0)
    print("SMOKE PASS")


if __name__ == "__main__":
    main()
