"""Create the naive + optimized agents on Lyzr Agent Studio via the public API."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from lyzr_log_agent.lyzr_client import LyzrClient  # noqa: E402

OUT = ROOT / "results" / "agent.json"


def _instructions(name: str) -> str:
    return (ROOT / "prompts" / name).read_text(encoding="utf-8")


def payload_naive() -> dict:
    return {
        "name": "Log Auto-Remediation (naive baseline)",
        "description": "Take-home naive baseline: one LLM call per raw log line, gpt-4o, no catalog.",
        "agent_role": "Senior SRE who comments on every log line",
        "agent_goal": "Explain each log line and recommend a fix, even if the line is noise.",
        "agent_instructions": _instructions("naive_agent.md"),
        "agent_output": "Prose plus a JSON object.",
        "provider_id": "openai",
        "model": "gpt-4o",
        "temperature": 0.7,
        "top_p": 1,
        "store_messages": True,
        "features": [],
    }


def payload_optimized() -> dict:
    return {
        "name": "Log Auto-Remediation (optimized)",
        "description": "Closed-set incident classifier + remediator. Catalog in instructions. No memory, no reflection.",
        "agent_role": "On-call auto-remediation agent",
        "agent_goal": "Filter noise, classify real incidents, pick an approved remediation or send to a human.",
        "agent_instructions": _instructions("optimized_agent.md"),
        "agent_output": "JSON only matching the closed-set schema.",
        "provider_id": "openai",
        "model": "gpt-4o-mini",
        "temperature": 0.0,
        "top_p": 0.1,
        "store_messages": False,
        "features": [],
        "response_format": {
            "type": "json_object",
        },
    }


def main() -> None:
    client = LyzrClient()
    if not client.enabled:
        print("LYZR_API_KEY is missing. Copy .env.example to .env and paste your Studio API key.")
        print("UI fallback: studio.lyzr.ai → create two agents using prompts/naive_agent.md and prompts/optimized_agent.md")
        sys.exit(1)

    naive = client.create_agent(payload_naive())
    optimized = client.create_agent(payload_optimized())
    naive_id = naive.get("agent_id") or naive.get("id") or naive.get("_id")
    opt_id = optimized.get("agent_id") or optimized.get("id") or optimized.get("_id")
    record = {
        "naive_agent": naive,
        "optimized_agent": optimized,
        "naive_agent_id": naive_id,
        "optimized_agent_id": opt_id,
        "studio_naive_url": f"https://studio.lyzr.ai/agent/{naive_id}",
        "studio_optimized_url": f"https://studio.lyzr.ai/agent/{opt_id}",
        "features_justification": {
            "knowledge_base": "OFF by default — 12-item catalog fits in instructions; RAG would add latency/tokens and can miss a row. Upload data/kb/approved_runbooks.md if the catalog grows.",
            "memory": "OFF on optimized (store_messages=false). Incidents are independent; memory leaks diagnoses across clusters and burns tokens.",
            "reflection": "OFF. A second pass blows the 4s p95 budget. Closed-set validator is cheaper.",
            "groundedness": "Implemented as a deterministic post-validator in the harness (remediation ∈ approved set), not Lyzr's paid groundedness module.",
            "orchestration": "OFF. Single specialist agent. A manager/worker graph would add a hop we cannot afford.",
            "structured_output": "ON for optimized (json_object). This is the feature that earns its keep.",
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, indent=2), encoding="utf-8")

    env_path = ROOT / ".env"
    if env_path.exists():
        text = env_path.read_text(encoding="utf-8")
        def upsert(key: str, val: str, blob: str) -> str:
            lines = blob.splitlines()
            found = False
            out_lines = []
            for line in lines:
                if line.startswith(key + "="):
                    out_lines.append(f"{key}={val}")
                    found = True
                else:
                    out_lines.append(line)
            if not found:
                out_lines.append(f"{key}={val}")
            return "\n".join(out_lines) + "\n"
        text = upsert("LYZR_NAIVE_AGENT_ID", str(naive_id), text)
        text = upsert("LYZR_OPTIMIZED_AGENT_ID", str(opt_id), text)
        env_path.write_text(text, encoding="utf-8")

    print("Created agents:")
    print(f"  naive:     {naive_id}")
    print(f"  optimized: {opt_id}")
    print(f"  wrote {OUT}")
    print("Paste these into .env if they were not auto-updated.")


if __name__ == "__main__":
    main()
