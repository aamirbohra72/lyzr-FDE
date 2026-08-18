"""Closed-set incident contract. The model may only emit values from this file."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "data" / "remediation_catalog.json"

SYNONYMS = {
    "db": "database",
    "postgres": "database",
    "postgresql": "database",
    "database_error": "database",
    "authentication": "auth",
    "authorization": "auth",
    "jwt": "auth",
    "oauth": "auth",
    "payment": "payments",
    "stripe": "payments",
    "redis": "cache",
    "caching": "cache",
    "app": "application",
    "npe": "application",
    "nullpointer": "application",
    "disk": "infrastructure",
    "infra": "infrastructure",
    "kafka": "streaming",
    "queue": "streaming",
    "none": "noise",
    "info": "noise",
    "healthcheck": "noise",
    "pool_exhausted": "connection_pool_exhaustion",
    "connection_pool": "connection_pool_exhaustion",
    "expired_token": "expired_credentials",
    "jwt_expired": "expired_credentials",
    "timeout": "downstream_timeout",
    "gateway_timeout": "downstream_timeout",
    "oom": "memory_pressure",
    "eviction": "memory_pressure",
    "npe_cause": "null_dereference",
    "null": "null_dereference",
    "enospc": "disk_full",
    "429": "rate_limited",
    "ratelimit": "rate_limited",
    "lag": "consumer_lag",
    "scale_redis": "scale_up_replicas",
    "restart_service": "restart_consumer",
    "page_oncall": "human_review",
    "fix_code": "rollback_deploy",
}


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def categories() -> list[str]:
    return list(load_catalog()["categories"])


def root_causes() -> list[str]:
    return list(load_catalog()["root_causes"])


def remediations() -> list[str]:
    return [r["id"] for r in load_catalog()["remediations"]]


def catalog_prompt_block() -> str:
    cat = load_catalog()
    rem_lines = "\n".join(f"- {r['id']}: {r['when']}" for r in cat["remediations"])
    return (
        "CATEGORIES (pick exactly one): "
        + ", ".join(cat["categories"])
        + "\nROOT CAUSES (pick exactly one): "
        + ", ".join(cat["root_causes"])
        + "\nREMEDIATIONS (pick exactly one; never invent a new one):\n"
        + rem_lines
    )


def canonicalize(value: str, allowed: list[str]) -> str | None:
    if not value:
        return None
    v = value.strip().lower().replace(" ", "_").replace("-", "_")
    if v in allowed:
        return v
    mapped = SYNONYMS.get(v)
    if mapped in allowed:
        return mapped
    return None
