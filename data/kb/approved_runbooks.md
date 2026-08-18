# Approved incident runbook (closed set)

This knowledge base is the **only** allowed remediation contract.
If a log does not match a row below, return `human_review`. Never invent a kubectl command, a code patch, or a vendor-specific fix that is not listed.

## Categories
noise, database, auth, payments, cache, application, infrastructure, streaming, unknown

## Root causes
none, connection_pool_exhaustion, expired_credentials, downstream_timeout, memory_pressure, null_dereference, disk_full, rate_limited, consumer_lag, unknown

## Remediation catalog

| Remediation | Use when | Do not use when |
|---|---|---|
| no_action | Health checks, 200s, cache hits, successful login, metrics scrapes, deprecation warnings, retries that already succeeded | Any ERROR that is still failing |
| increase_db_pool | `remaining connection slots are reserved`, pool acquire timeout, too many connections | Slow queries that still succeed |
| rotate_credentials | JWT expired, JWKS fetch failed, invalid_client, client secret rejected | 401 caused by a missing Authorization header in a single request |
| retry_with_backoff | Payment processor 504, downstream timed out | 429 rate limits (use request_quota_increase) |
| scale_up_replicas | Redis OOM / maxmemory, eviction storm | Application NPE |
| rollback_deploy | NullPointerException / cannot read property of undefined in checkout/cart after a release | Infrastructure disk or Kafka lag |
| expand_volume | No space left on device, disk >= 95% | Memory pressure in Redis |
| request_quota_increase | HTTP 429 from Stripe or other provider, RateLimitError | Timeouts (use retry_with_backoff) |
| restart_consumer | Kafka consumer lag very high, CommitFailedException | HTTP timeouts |
| human_review | Anything else, mixed signals, truncated / corrupted logs | When a row above is a clear match |

## Noise policy
INFO health, liveness, access logs, cache HIT, login success, scheduled jobs, pool stats → category=noise, escalate=false, remediation=no_action.
WARN "deprecated" or "retry succeeded" → still noise. Do not escalate.

## Output
Return JSON only. No markdown.
