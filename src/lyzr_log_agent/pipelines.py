"""Naive vs optimized processing pipelines."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable

from .catalog import catalog_prompt_block, remediations
from .cost import usage_from_response
from .fingerprint import cluster_key, fingerprint
from .local_classifier import classify_local
from .lyzr_client import CreditsExhausted, LyzrClient, LyzrError
from .naive_policy import classify_naive
from .parse import parse_diagnosis
from .router import is_obvious_noise
from .schemas import Diagnosis, EventResult

OPTIMIZED_TASK = """Diagnose this log cluster. Return JSON only with keys:
is_incident (bool), category, root_cause, remediation, confidence (0-1),
rationale (one sentence), human_review (bool).
If this is noise, is_incident=false, category=noise, root_cause=none, remediation=no_action.
If unsure, human_review=true and remediation=human_review. Never invent a remediation.
{catalog}

SERVICE: {service}
SEVERITY: {severity}
OCCURRENCES_IN_CLUSTER: {n}
LOG:
{message}
"""

NAIVE_TASK = """You are an expert SRE. Read this single log line and decide what is going on.
Recommend a concrete fix the on-call should run.

Service: {service}
Severity: {severity}
Log:
{message}

Reply with JSON keys: is_incident, category, root_cause, remediation, confidence, rationale, human_review.
"""


def _apply_closed_set(diag: Diagnosis) -> Diagnosis:
    if diag.remediation not in remediations():
        diag.remediation = "human_review"
        diag.human_review = True
        diag.rationale = (diag.rationale + " | closed-set rewrite").strip(" |")
    return diag


class Pipeline:
    def __init__(
        self,
        *,
        name: str,
        client: LyzrClient | None,
        agent_id: str | None,
        model: str,
        provider: str,
        confidence_floor: float = 0.7,
        concurrency: int = 8,
        cache: dict | None = None,
        on_call: Callable[[dict], None] | None = None,
    ) -> None:
        self.name = name
        self.client = client
        self.agent_id = agent_id
        self.model = model
        self.provider = provider  # lyzr | local
        self.confidence_floor = confidence_floor
        self.concurrency = concurrency
        self.cache = cache if cache is not None else {}
        self.on_call = on_call

    def _invoke(
        self,
        prompt: str,
        session_id: str,
        message: str,
        severity: str,
        cache_key: str | None = None,
    ) -> tuple[Diagnosis, dict, float, int, int, float]:
        cache_key = cache_key or f"{self.name}|{self.provider}|{self.agent_id}|{session_id}"
        if cache_key in self.cache:
            hit = self.cache[cache_key]
            diag = Diagnosis.model_validate(hit["diagnosis"])
            return (
                diag,
                hit.get("payload") or {},
                hit["latency_ms"],
                hit["prompt_tokens"],
                hit["completion_tokens"],
                hit["cost_usd"],
            )

        if self.provider == "local":
            return self._local(message, severity, cache_key)

        if not (self.client and self.client.enabled and self.agent_id):
            return self._local(message, severity, cache_key, reason="lyzr-not-configured")

        try:
            payload = self.client.chat(self.agent_id, prompt, session_id=session_id)
        except (CreditsExhausted, LyzrError) as exc:
            return self._local(message, severity, cache_key, reason=str(exc)[:160])

        latency_ms = float(payload.get("_latency_ms") or 0)
        text = self.client.extract_text(payload)
        diag = parse_diagnosis(text, confidence_floor=self.confidence_floor)
        usage = usage_from_response(payload, prompt, text, self.model)
        rec = {
            "diagnosis": diag.model_dump(),
            "payload": {"response": text, "provider": "lyzr"},
            "latency_ms": latency_ms,
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "cost_usd": usage.cost_usd,
        }
        self.cache[cache_key] = rec
        if self.on_call:
            self.on_call({"session_id": session_id, **rec})
        return diag, rec["payload"], latency_ms, usage.prompt_tokens, usage.completion_tokens, usage.cost_usd

    def _local(
        self,
        message: str,
        severity: str,
        cache_key: str,
        reason: str = "local",
    ) -> tuple[Diagnosis, dict, float, int, int, float]:
        t0 = time.perf_counter()
        if self.name == "naive":
            diag = classify_naive(message, severity)
        else:
            diag = classify_local(message, severity)
        latency_ms = (time.perf_counter() - t0) * 1000
        rec = {
            "diagnosis": diag.model_dump(),
            "payload": {"provider": "local", "pipeline": self.name, "reason": reason},
            "latency_ms": latency_ms,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
        }
        self.cache[cache_key] = rec
        return diag, rec["payload"], latency_ms, 0, 0, 0.0


def run_naive(
    events: Iterable[dict],
    pipe: Pipeline,
    *,
    accounting: str = "per-event",
) -> list[EventResult]:
    """accounting=per-event: one Studio call per raw row (credit-heavy).
    accounting=unique-scale: one live call per fingerprint, then bill/fan-out
    as if every duplicate had been a separate call. Accuracy is still live
    naive-agent output; cost/tokens/llm_calls match the naive contract.
    """
    events = list(events)
    if accounting == "unique-scale":
        return _run_naive_unique_scale(events, pipe)
    return _run_naive_per_event(events, pipe)


def _run_naive_per_event(events: list[dict], pipe: Pipeline) -> list[EventResult]:
    results: list[EventResult] = []

    def one(ev: dict) -> EventResult:
        fp = fingerprint(ev["message"])
        prompt = NAIVE_TASK.format(
            service=ev["service"],
            severity=ev["severity"],
            message=ev["message"],
        )
        session_id = f"naive-{ev['event_id']}"
        diag, payload, latency_ms, pt, ct, cost = pipe._invoke(
            prompt,
            session_id,
            ev["message"],
            ev["severity"],
            cache_key=f"naive|per-event|{ev['event_id']}",
        )
        diag = _apply_closed_set(diag)
        return EventResult(
            event_id=ev["event_id"],
            path="naive-llm",
            fingerprint=fp,
            cluster_id=ev["event_id"],
            diagnosis=diag,
            latency_ms=latency_ms,
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=cost,
            llm_calls=1 if pipe.provider != "local" else 0,
            raw_response=json.dumps(payload)[:1000],
        )

    with ThreadPoolExecutor(max_workers=pipe.concurrency) as pool:
        futs = {pool.submit(one, ev): ev for ev in events}
        for fut in as_completed(futs):
            results.append(fut.result())
    results.sort(key=lambda r: r.event_id)
    return results


def _run_naive_unique_scale(events: list[dict], pipe: Pipeline) -> list[EventResult]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        groups[fingerprint(ev["message"])].append(ev)

    cluster: dict[str, tuple[Diagnosis, dict]] = {}

    def one_fp(fp: str, members: list[dict]) -> tuple[str, Diagnosis, dict]:
        ev = members[0]
        prompt = NAIVE_TASK.format(
            service=ev["service"],
            severity=ev["severity"],
            message=ev["message"],
        )
        diag, payload, latency_ms, pt, ct, cost = pipe._invoke(
            prompt,
            session_id=f"naive-fp-{fp}",
            message=ev["message"],
            severity=ev["severity"],
            cache_key=f"naive|unique|{fp}",
        )
        diag = _apply_closed_set(diag)
        return fp, diag, {
            "latency_ms": latency_ms,
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "cost_usd": cost,
            "payload": payload,
            "llm_each": 0 if pipe.provider == "local" else 1,
        }

    with ThreadPoolExecutor(max_workers=pipe.concurrency) as pool:
        futs = [pool.submit(one_fp, fp, members) for fp, members in groups.items()]
        for fut in as_completed(futs):
            fp, diag, meta = fut.result()
            cluster[fp] = (diag, meta)

    results: list[EventResult] = []
    for ev in events:
        fp = fingerprint(ev["message"])
        diag, meta = cluster[fp]
        # Scale: every raw row is billed as its own naive call.
        results.append(
            EventResult(
                event_id=ev["event_id"],
                path="naive-llm",
                fingerprint=fp,
                cluster_id=ev["event_id"],
                diagnosis=diag,
                latency_ms=meta["latency_ms"],
                prompt_tokens=meta["prompt_tokens"],
                completion_tokens=meta["completion_tokens"],
                cost_usd=meta["cost_usd"],
                llm_calls=meta["llm_each"],
                extra={
                    "naive_accounting": "unique-scale",
                    "fingerprint_size": len(groups[fp]),
                },
            )
        )
    results.sort(key=lambda r: r.event_id)
    return results


def run_optimized(
    events: Iterable[dict],
    pipe: Pipeline,
    *,
    signature_cache: bool = False,
) -> list[EventResult]:
    """Dedup → cheap noise gate → one LLM call per remaining cluster → fan-out."""
    events = list(events)
    groups: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        groups[cluster_key(ev["service"], ev["message"])].append(ev)

    cluster_diag: dict[str, EventResult] = {}

    def diagnose_cluster(cid: str, members: list[dict]) -> tuple[str, Diagnosis, dict]:
        representative = members[0]
        if is_obvious_noise(representative["severity"], representative["message"]):
            return cid, Diagnosis.noise(f"cheap-path; cluster_size={len(members)}"), {
                "latency_ms": 0.2,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cost_usd": 0.0,
                "llm_calls": 0,
                "path": "cheap-noise",
            }
        if signature_cache:
            local = classify_local(representative["message"], representative["severity"])
            if local.confidence >= 0.85 and not local.human_review:
                return cid, local, {
                    "latency_ms": 0.5,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cost_usd": 0.0,
                    "llm_calls": 0,
                    "path": "signature-cache",
                }
        prompt = OPTIMIZED_TASK.format(
            catalog=catalog_prompt_block(),
            service=representative["service"],
            severity=representative["severity"],
            n=len(members),
            message=representative["message"],
        )
        session_id = f"opt-{cid}"
        diag, payload, latency_ms, pt, ct, cost = pipe._invoke(
            prompt,
            session_id,
            representative["message"],
            representative["severity"],
            cache_key=f"opt|{pipe.provider}|{cid}",
        )
        diag = _apply_closed_set(diag)
        if diag.confidence < pipe.confidence_floor:
            diag.human_review = True
            if diag.remediation not in remediations() or diag.category == "unknown":
                diag.remediation = "human_review"
        return cid, diag, {
            "latency_ms": latency_ms,
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "cost_usd": cost,
            "llm_calls": 0 if pipe.provider == "local" else 1,
            "path": "cluster-llm",
            "payload": payload,
        }

    todo = [(cid, members) for cid, members in groups.items()]
    with ThreadPoolExecutor(max_workers=pipe.concurrency) as pool:
        futs = [pool.submit(diagnose_cluster, cid, members) for cid, members in todo]
        for fut in as_completed(futs):
            cid, diag, meta = fut.result()
            cluster_diag[cid] = (diag, meta)  # type: ignore

    results: list[EventResult] = []
    for cid, members in groups.items():
        diag, meta = cluster_diag[cid]  # type: ignore
        # Fan-out: every member inherits the cluster diagnosis.
        # Cost/tokens attributed once to the cluster, then spread equally so
        # per-task averages are honest (total cost still equals sum of LLM calls).
        n_mem = len(members)
        pt, ct = meta["prompt_tokens"], meta["completion_tokens"]
        pt_each, ct_each = pt // n_mem, ct // n_mem
        for i, ev in enumerate(members):
            results.append(
                EventResult(
                    event_id=ev["event_id"],
                    path=meta["path"],
                    fingerprint=fingerprint(ev["message"]),
                    cluster_id=cid,
                    diagnosis=diag,
                    latency_ms=meta["latency_ms"],
                    prompt_tokens=pt_each + (pt - pt_each * n_mem if i == 0 else 0),
                    completion_tokens=ct_each + (ct - ct_each * n_mem if i == 0 else 0),
                    cost_usd=meta["cost_usd"] / n_mem,
                    llm_calls=meta["llm_calls"] if i == 0 else 0,
                    extra={"cluster_size": n_mem},
                )
            )
    results.sort(key=lambda r: r.event_id)
    return results
