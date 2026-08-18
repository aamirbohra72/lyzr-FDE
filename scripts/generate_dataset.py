"""Deterministic Track A corpus.

The assignment allows replacing the provided CSVs with equivalent data if
documented. This generator is calibrated to the spec:

- ~455 events
- ~16 distinct *normalized* message fingerprints (heavy duplication)
- ~200 pure noise
- 40 labeled incidents with category / root-cause / remediation
- Messy inputs: request ids, timestamps, multiline stack frames

Ground truth is never passed to the agent. It lives in columns the harness
scores against after the run.
"""

from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "track_a_logs.csv"

SERVICES = [
    "checkout-api",
    "auth-svc",
    "payments-gw",
    "cart-svc",
    "inventory-svc",
    "notify-svc",
    "api-gateway",
    "worker-jobs",
]

# 8 noise templates + 8 incident templates = 16 distinct fingerprints
# after timestamp/id stripping.

NOISE = [
    (
        "INFO",
        "{svc}",
        "GET /health z=ok status=200 latency_ms=4 host={host} rid={rid}",
    ),
    (
        "INFO",
        "{svc}",
        "liveness probe passed kube_probe=http host={host} rid={rid}",
    ),
    (
        "INFO",
        "{svc}",
        "cache HIT key=session:{sid} ttl=300 rid={rid}",
    ),
    (
        "INFO",
        "auth-svc",
        "login success user_hash={sid} method=password rid={rid}",
    ),
    (
        "INFO",
        "api-gateway",
        "metrics scrape /metrics 200 bytes=2048 rid={rid}",
    ),
    (
        "INFO",
        "{svc}",
        "scheduled job completed job=session-cleanup rows=12 duration_ms=88 rid={rid}",
    ),
    (
        "INFO",
        "{svc}",
        "connection pool stats active=3 idle=12 waiters=0 rid={rid}",
    ),
    (
        "INFO",
        "api-gateway",
        "GET /api/v1/cart status=200 bytes=512 rid={rid} ua=okhttp",
    ),
    (
        "WARN",
        "{svc}",
        "deprecated API usage endpoint=/v1/orders/legacy caller=mobile-ios rid={rid} — still served",
    ),
    (
        "WARN",
        "{svc}",
        "retry succeeded on attempt=2 op=fetch-profile rid={rid} elapsed_ms=40",
    ),
]

INCIDENTS = [
    {
        "key": "db_pool",
        "severity": "ERROR",
        "service": "checkout-api",
        "gt_category": "database",
        "gt_root_cause": "connection_pool_exhaustion",
        "gt_remediation": "increase_db_pool",
        "canonical": (
            "org.postgresql.util.PSQLException: FATAL: remaining connection slots are reserved "
            "for non-replication superuser connections datasource=checkout-db "
            "pool=HikariPool-1 active=50 idle=0 awaiting=24 rid={rid}\n"
            "    at com.zaxxer.hikari.pool.HikariPool.getConnection(HikariPool.java:180)\n"
            "    at com.lyzr.checkout.OrderRepo.insert(OrderRepo.java:88)"
        ),
        "paraphrase": (
            "Could not obtain JDBC connection from pool after 30000ms: "
            "HikariPool-1 - Connection is not available, request timed out after 30000ms "
            "(checkout-db, active=50). rid={rid}"
        ),
    },
    {
        "key": "auth_jwt",
        "severity": "ERROR",
        "service": "auth-svc",
        "gt_category": "auth",
        "gt_root_cause": "expired_credentials",
        "gt_remediation": "rotate_credentials",
        "canonical": (
            "com.lyzr.auth.JwtException: JWT expired at 2026-08-17T12:00:00Z, "
            "current time 2026-08-17T14:22:01Z. Also failed to fetch JWKS from "
            "https://idp.internal/.well-known/jwks.json status=401 invalid_client rid={rid}\n"
            "    at com.lyzr.auth.TokenVerifier.verify(TokenVerifier.java:64)"
        ),
        "paraphrase": (
            "OAuth token rejected: invalid_client — client secret no longer accepted by idp.internal. "
            "JWKS refresh failed with 401. rid={rid}"
        ),
    },
    {
        "key": "pay_timeout",
        "severity": "ERROR",
        "service": "payments-gw",
        "gt_category": "payments",
        "gt_root_cause": "downstream_timeout",
        "gt_remediation": "retry_with_backoff",
        "canonical": (
            "PaymentProcessorException: POST https://api.stripe.com/v1/charges → HTTP 504 Gateway Timeout "
            "after 15000ms charge_id=ch_pending rid={rid}\n"
            "    at com.lyzr.pay.StripeClient.charge(StripeClient.java:201)"
        ),
        "paraphrase": (
            "payments-gw: downstream payment-processor timed out after 15000ms (gateway timeout). "
            "No charge confirmation received. rid={rid}"
        ),
    },
    {
        "key": "redis_oom",
        "severity": "ERROR",
        "service": "cart-svc",
        "gt_category": "cache",
        "gt_root_cause": "memory_pressure",
        "gt_remediation": "scale_up_replicas",
        "canonical": (
            "redis.clients.jedis.exceptions.JedisDataException: OOM command not allowed when used memory > 'maxmemory'. "
            "evicted_keys=18420 used_memory=2040109465 maxmemory=2040109465 rid={rid}"
        ),
        "paraphrase": (
            "Redis eviction storm: used_memory at maxmemory, keys evicted continuously on cart-svc replica. "
            "SET session failed. rid={rid}"
        ),
    },
    {
        "key": "npe_cart",
        "severity": "ERROR",
        "service": "checkout-api",
        "gt_category": "application",
        "gt_root_cause": "null_dereference",
        "gt_remediation": "rollback_deploy",
        "canonical": (
            "java.lang.NullPointerException: Cannot invoke \"Cart.getItems()\" because \"cart\" is null "
            "at com.lyzr.checkout.CartService.addItem(CartService.java:41) deploy=checkout-api:1.18.0 rid={rid}\n"
            "    at com.lyzr.checkout.CheckoutController.post(CheckoutController.java:22)"
        ),
        "paraphrase": (
            "TypeError: Cannot read properties of undefined (reading 'items') in checkout CartService.addItem "
            "after deploy checkout-api:1.18.0 rid={rid}"
        ),
    },
    {
        "key": "disk_full",
        "severity": "ERROR",
        "service": "worker-jobs",
        "gt_category": "infrastructure",
        "gt_root_cause": "disk_full",
        "gt_remediation": "expand_volume",
        "canonical": (
            "java.io.IOException: No space left on device writing /var/log/worker/jobs.log "
            "disk_used_pct=97 mount=/var host={host} rid={rid}"
        ),
        "paraphrase": (
            "filesystem /var at 96% on worker-jobs; log rotation failed: ENOSPC (no space left on device) rid={rid}"
        ),
    },
    {
        "key": "stripe_429",
        "severity": "ERROR",
        "service": "payments-gw",
        "gt_category": "payments",
        "gt_root_cause": "rate_limited",
        "gt_remediation": "request_quota_increase",
        "canonical": (
            "com.stripe.exception.RateLimitError: HTTP 429 Too Many Requests from api.stripe.com "
            "retry-after=12 request-id=req_stripe_{sid} rid={rid}"
        ),
        "paraphrase": (
            "Stripe RateLimitError 429 on /v1/payment_intents; quota exceeded for live mode. rid={rid}"
        ),
    },
    {
        "key": "kafka_lag",
        "severity": "ERROR",
        "service": "inventory-svc",
        "gt_category": "streaming",
        "gt_root_cause": "consumer_lag",
        "gt_remediation": "restart_consumer",
        "canonical": (
            "org.apache.kafka.clients.consumer.CommitFailedException: Commit cannot be completed since the group "
            "has already rebalanced. consumer_lag=128441 topic=inventory.updates group=inventory-svc-g1 rid={rid}"
        ),
        "paraphrase": (
            "kafka consumer lag=120000 on inventory.updates (group inventory-svc-g1); offset commit failed after rebalance. rid={rid}"
        ),
    },
]


def _rid(rng: random.Random) -> str:
    return f"req_{rng.randrange(10**12):012d}"


def _sid(rng: random.Random) -> str:
    return f"{rng.randrange(16**8):08x}"


def _host(rng: random.Random) -> str:
    return f"ip-10-0-{rng.randint(1, 9)}-{rng.randint(4, 250)}"


def _ts(rng: random.Random, start: datetime) -> str:
    delta = timedelta(seconds=rng.randint(0, 6 * 3600), milliseconds=rng.randint(0, 999))
    return (start + delta).isoformat()


def _render(template: str, rng: random.Random, service: str) -> str:
    return template.format(
        rid=_rid(rng),
        sid=_sid(rng),
        host=_host(rng),
        svc=service,
    )


def main() -> None:
    rng = random.Random(42)
    start = datetime(2026, 8, 17, 8, 0, tzinfo=timezone.utc)
    rows: list[dict] = []
    n = 0

    def add(
        service: str,
        severity: str,
        message: str,
        labeled: bool,
        gt_category: str = "",
        gt_root_cause: str = "",
        gt_remediation: str = "",
        is_noise: str = "no",
    ) -> None:
        nonlocal n
        n += 1
        rows.append(
            {
                "event_id": f"evt-{n:06d}",
                "ts": _ts(rng, start),
                "service": service,
                "severity": severity,
                "message": message,
                "gt_category": gt_category if labeled else "",
                "gt_root_cause": gt_root_cause if labeled else "",
                "gt_remediation": gt_remediation if labeled else "",
                "is_labeled": "yes" if labeled else "no",
                "is_noise": is_noise,
            }
        )

    # ~200 noise. 10 templates × 20 = 200.
    for _ in range(20):
        for severity, service_tmpl, msg_tmpl in NOISE:
            service = rng.choice(SERVICES) if service_tmpl == "{svc}" else service_tmpl
            add(
                service=service,
                severity=severity,
                message=_render(msg_tmpl, rng, service),
                labeled=False,
                is_noise="yes",
            )

    # 40 labeled: 5 per incident type (3 canonical + 2 paraphrase).
    for spec in INCIDENTS:
        for i in range(5):
            tmpl = spec["canonical"] if i < 3 else spec["paraphrase"]
            add(
                service=spec["service"],
                severity=spec["severity"],
                message=_render(tmpl, rng, spec["service"]),
                labeled=True,
                gt_category=spec["gt_category"],
                gt_root_cause=spec["gt_root_cause"],
                gt_remediation=spec["gt_remediation"],
                is_noise="no",
            )

    # Remaining unlabeled incident duplicates to reach ~455.
    # 455 - 200 noise - 40 labeled = 215 unlabeled incidents.
    unlabeled_needed = 215
    while unlabeled_needed:
        spec = INCIDENTS[unlabeled_needed % len(INCIDENTS)]
        tmpl = spec["canonical"] if unlabeled_needed % 3 else spec["paraphrase"]
        add(
            service=spec["service"],
            severity=spec["severity"],
            message=_render(tmpl, rng, spec["service"]),
            labeled=False,
            is_noise="no",
        )
        unlabeled_needed -= 1

    rng.shuffle(rows)
    for i, row in enumerate(rows, start=1):
        row["event_id"] = f"evt-{i:06d}"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "event_id",
        "ts",
        "service",
        "severity",
        "message",
        "gt_category",
        "gt_root_cause",
        "gt_remediation",
        "is_labeled",
        "is_noise",
    ]
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    labeled = sum(1 for r in rows if r["is_labeled"] == "yes")
    noise = sum(1 for r in rows if r["is_noise"] == "yes")
    print(f"Wrote {len(rows)} rows to {OUT}")
    print(f"  labeled={labeled} noise={noise} incidents={len(rows) - noise}")


if __name__ == "__main__":
    main()
