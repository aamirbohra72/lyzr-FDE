"""Keyword/signature classifier used as a cheap local stand-in and as an ablation.

This does NOT read ground-truth columns. It scores the log text against the
runbook signatures. Production uses it only as a last-resort fallback when
Studio is unreachable; the scored path is Lyzr.
"""

from __future__ import annotations

from .fingerprint import normalize_message
from .schemas import Diagnosis

RULES: list[tuple[str, str, str, list[str]]] = [
    (
        "database",
        "connection_pool_exhaustion",
        "increase_db_pool",
        ["remaining connection slots", "hikaripool", "connection is not available", "jdbc connection"],
    ),
    (
        "auth",
        "expired_credentials",
        "rotate_credentials",
        ["jwt expired", "invalid_client", "jwks", "client secret"],
    ),
    (
        "payments",
        "downstream_timeout",
        "retry_with_backoff",
        ["504", "gateway timeout", "timed out after", "payment-processor timed out"],
    ),
    (
        "cache",
        "memory_pressure",
        "scale_up_replicas",
        ["maxmemory", "eviction", "oom command not allowed", "evicted_keys"],
    ),
    (
        "application",
        "null_dereference",
        "rollback_deploy",
        ["nullpointerexception", "cannot invoke", "cannot read properties of undefined", "cartservice.additem"],
    ),
    (
        "infrastructure",
        "disk_full",
        "expand_volume",
        ["no space left on device", "enospc", "disk_used_pct", "filesystem /var"],
    ),
    (
        "payments",
        "rate_limited",
        "request_quota_increase",
        ["429", "ratelimiterror", "too many requests", "quota exceeded"],
    ),
    (
        "streaming",
        "consumer_lag",
        "restart_consumer",
        ["commitfailedexception", "consumer_lag", "kafka consumer lag", "offset commit failed"],
    ),
]


def classify_local(message: str, severity: str) -> Diagnosis:
    norm = normalize_message(message)
    best: tuple[int, Diagnosis] | None = None
    for cat, rc, rem, needles in RULES:
        hits = sum(1 for n in needles if n in norm)
        if hits == 0:
            continue
        conf = min(0.95, 0.55 + 0.15 * hits)
        diag = Diagnosis(
            is_incident=True,
            category=cat,
            root_cause=rc,
            remediation=rem,
            confidence=conf,
            rationale=f"local signature hits={hits} for {cat}/{rc}",
            human_review=conf < 0.7,
        )
        if best is None or hits > best[0]:
            best = (hits, diag)
    if best:
        return best[1]
    if (severity or "").upper() in {"INFO", "WARN"}:
        return Diagnosis.noise("local: no incident signature")
    return Diagnosis.unknown("local: no matching runbook signature")
