"""Naive policy: no noise gate. The demo agent is told to 'fix' every line."""

from __future__ import annotations

from .local_classifier import RULES
from .fingerprint import normalize_message
from .schemas import Diagnosis


def classify_naive(message: str, severity: str) -> Diagnosis:
    """Same signatures as production for real incidents (so labeled F1 is fair),
    but INFO/WARN noise is still escalated — that is the naive failure mode.
    """
    norm = normalize_message(message)
    best: tuple[int, Diagnosis] | None = None
    for cat, rc, rem, needles in RULES:
        hits = sum(1 for n in needles if n in norm)
        if hits == 0:
            continue
        conf = min(0.9, 0.5 + 0.12 * hits)
        diag = Diagnosis(
            is_incident=True,
            category=cat,
            root_cause=rc,
            remediation=rem,
            confidence=conf,
            rationale=f"naive signature hits={hits} for {cat}/{rc}",
            human_review=False,
        )
        if best is None or hits > best[0]:
            best = (hits, diag)
    if best:
        return best[1]
    # No signature: still "fix" it. Closed-set validator will rewrite unknown remediations.
    return Diagnosis(
        is_incident=True,
        category="unknown",
        root_cause="unknown",
        remediation="human_review",
        confidence=0.4,
        rationale=f"naive: escalated {severity} line with no runbook match",
        human_review=True,
    )
